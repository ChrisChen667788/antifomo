from uuid import UUID


def ensure(ok):
    if not ok:
        raise ValueError("invalid_or_out_of_scope")


def identifier(raw):
    ensure(isinstance(raw, str) and str(UUID(raw)) == raw)
    return raw
