"""Frozen R3 expand-only migration helpers; never consult live ORM metadata.

Legacy demo startup uses create_all before Alembic. Adopt only an exact table
shape, preserving populated rows; refuse incompatible drift for manual repair.
"""
import sqlalchemy as sa


def create_table_or_adopt(op, name, *elements, **kwargs):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(name):
        return op.create_table(name, *elements, **kwargs)
    columns = {column.name: column for column in elements if isinstance(column, sa.Column)}
    actual = {column['name']: column for column in inspector.get_columns(name)}
    if set(actual) != set(columns):
        raise RuntimeError(f'R3 schema drift in {name}: column set differs; no data was deleted')
    for key, expected in columns.items():
        observed = actual[key]
        if str(observed['type'].compile(dialect=bind.dialect)).lower() != str(expected.type.compile(dialect=bind.dialect)).lower() or observed['nullable'] != expected.nullable:
            raise RuntimeError(f'R3 schema drift in {name}.{key}: type/nullability differs')
    pk = next((tuple(e._pending_colargs) for e in elements if isinstance(e, sa.PrimaryKeyConstraint)), ())
    if tuple(inspector.get_pk_constraint(name)['constrained_columns']) != pk:
        raise RuntimeError(f'R3 schema drift in {name}: primary key differs')
    # Column names on unattached constraints are retained in _pending_colargs.
    expected_unique = {tuple(e._pending_colargs) for e in elements if isinstance(e, sa.UniqueConstraint)}
    actual_unique = {tuple(e['column_names']) for e in inspector.get_unique_constraints(name)}
    if expected_unique != actual_unique:
        raise RuntimeError(f'R3 schema drift in {name}: unique constraints differ')
    expected_fk = {(tuple(e.column_keys), tuple(f.target_fullname for f in e.elements), e.ondelete or '') for e in elements if isinstance(e, sa.ForeignKeyConstraint)}
    actual_fk = {(tuple(e['constrained_columns']), tuple(e['referred_table'] + '.' + c for c in e['referred_columns']), (e.get('options') or {}).get('ondelete', '')) for e in inspector.get_foreign_keys(name)}
    if expected_fk != actual_fk:
        raise RuntimeError(f'R3 schema drift in {name}: foreign keys differ')
    normal = lambda value: ''.join(str(value).lower().split()).replace('(', '').replace(')', '').replace('"', '')
    expected_checks = {normal(e.sqltext) for e in elements if isinstance(e, sa.CheckConstraint)}
    actual_checks = {normal(e['sqltext']) for e in inspector.get_check_constraints(name)}
    if expected_checks != actual_checks:
        raise RuntimeError(f'R3 schema drift in {name}: checks differ')


def create_index_or_adopt(op, name, table_name, columns, unique=False, **kwargs):
    existing = next((i for i in sa.inspect(op.get_bind()).get_indexes(table_name) if i['name'] == name), None)
    if existing:
        if existing['column_names'] != columns or bool(existing['unique']) != unique:
            raise RuntimeError(f'R3 schema drift in index {name}')
        return
    op.create_index(name, table_name, columns, unique=unique, **kwargs)


def install_append_only(op, table_names):
    import re
    for name in table_names:
        if not re.fullmatch(r'[a-z_]+', name):
            raise ValueError('Fixed migration table names required')
        if op.get_bind().dialect.name == 'sqlite':
            for action in ['UPDATE', 'DELETE']:
                op.execute(sa.text(f"CREATE TRIGGER IF NOT EXISTS af_r3_{name}_{action.lower()} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT, 'R3 history is append-only'); END"))
        elif op.get_bind().dialect.name == 'postgresql':
            op.execute(sa.text("CREATE OR REPLACE FUNCTION af_r3_history_guard_v1() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'R3 history is append-only'; END; $$"))
            trigger = 'af_r3_' + name
            op.execute(sa.text(f'DROP TRIGGER IF EXISTS {trigger} ON {name}'))
            op.execute(sa.text(f'CREATE TRIGGER {trigger} BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION af_r3_history_guard_v1()'))
