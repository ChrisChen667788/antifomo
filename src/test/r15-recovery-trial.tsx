// Isolated, in-memory rehearsal only. No product entry point or persistence.
// A real device handoff needs a verified loss and an authorized key service.
import { useEffect, useState } from "react";
const fields = ["follow_up_owner", "unknowns"] as const;
type Field = (typeof fields)[number];
export type Input = Record<Field, string>;
export type Scope = {
  space: string;
  owner: string;
  project: string;
  draft: string;
  baseRevision: number;
};
export type Grant = Scope & {
  consent: boolean;
  verifiedLoss: boolean;
  sourceCurrent: boolean;
  unsigned: boolean;
  key: CryptoKey | null;
  keyId: string;
  fields: Field[];
  until: number;
};
type Header = Scope & {
  device: string;
  at: number;
  expires: number;
  copyRevision: number;
  keyId: string;
};
const encode = (s: string) => new TextEncoder().encode(s);
const denied = () => {
  throw new Error("请重新查证授权和草稿版本");
};
function allowed(scope: Scope, g: Grant, now: number) {
  return (
    g.consent &&
    g.verifiedLoss &&
    g.unsigned &&
    g.sourceCurrent &&
    g.key &&
    g.keyId &&
    now < g.until &&
    g.until - now <= 86400000 &&
    scope.space === g.space &&
    scope.owner === g.owner &&
    scope.project === g.project &&
    scope.draft === g.draft &&
    scope.baseRevision === g.baseRevision
  );
}
function clean(delta: Partial<Input>, g: Grant) {
  if (
    !Object.keys(delta).length ||
    Object.entries(delta).some(
      ([field, value]) =>
        !fields.includes(field as Field) ||
        !g.fields.includes(field as Field) ||
        typeof value !== "string" ||
        value.length > 240 ||
        /bearer\s|password|token|data:|-----BEGIN|密钥|经验原文|附件|已签发/i.test(value),
    )
  )
    denied();
  return delta;
}
export class RecoveryTrial {
  private active = true;
  private entries = new Map<
    string,
    { header: Header; iv: Uint8Array<ArrayBuffer>; ciphertext: ArrayBuffer }
  >();
  constructor(
    private readonly current: () => Grant,
    private readonly now = () => Date.now(),
  ) {}
  get size() {
    return this.entries.size;
  }
  private check(scope: Scope, header?: Header) {
    const g = this.current();
    if (
      !this.active ||
      !allowed(scope, g, this.now()) ||
      (header &&
        (header.keyId !== g.keyId || this.now() >= header.expires || !allowed(header, g, this.now())))
    )
      return denied();
    return g;
  }
  async save(scope: Scope, device: string, expected: number, delta: Partial<Input>) {
    const g = this.check(scope);
    const previous = this.entries.get(device);
    if (previous) this.check(scope, previous.header);
    if ((previous?.header.copyRevision ?? 0) !== expected) return denied();
    const header = {
      space: scope.space,
      owner: scope.owner,
      project: scope.project,
      draft: scope.draft,
      baseRevision: scope.baseRevision,
      device,
      at: this.now(),
      expires: g.until,
      copyRevision: expected + 1,
      keyId: g.keyId,
    };
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ciphertext = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv, additionalData: encode(JSON.stringify(header)) },
      g.key!,
      encode(JSON.stringify(clean(delta, g))),
    );
    const live = this.check(scope, header);
    if (live.key !== g.key || this.entries.get(device) !== previous) return denied();
    clean(delta, live);
    this.entries.set(device, { header, iv, ciphertext });
    return { ...header };
  }
  async read(scope: Scope, device: string) {
    const entry = this.entries.get(device);
    if (!entry) return denied();
    const { header, iv, ciphertext } = entry;
    const g = this.check(scope, header);
    let decoded: ArrayBuffer;
    try {
      decoded = await crypto.subtle.decrypt(
        { name: "AES-GCM", iv, additionalData: encode(JSON.stringify(header)) },
        g.key!,
        ciphertext,
      );
    } catch {
      return denied();
    }
    const live = this.check(scope, header);
    if (g.key !== live.key || this.entries.get(device) !== entry) return denied();
    return { meta: { ...header }, delta: clean(JSON.parse(new TextDecoder().decode(decoded)), live) };
  }
  purge(stop = false) {
    if (stop) this.active = false;
    const before = this.size;
    for (const [device, item] of this.entries)
      if (stop || this.now() >= item.header.expires) this.entries.delete(device);
    return { removed: before - this.size, remaining: this.size, stopped: !this.active };
  }
}
export function compare(base: Input, local: Input, other: Partial<Input>) {
  const preview = { ...local };
  const conflicts: Field[] = [];
  for (const field of fields) {
    const remote = other[field];
    if (remote === undefined || remote === base[field] || remote === local[field]) continue;
    if (local[field] === base[field]) preview[field] = remote;
    else conflicts.push(field);
  }
  return { preview, conflicts };
}
export function RecoveryPreview({
  meta,
  base,
  local,
  delta,
  valid,
  onRestore,
}: {
  meta: Header;
  base: Input;
  local: Input;
  delta: Partial<Input>;
  valid: () => boolean;
  onRestore: (draft: Input) => void;
}) {
  const [picks, pick] = useState<Partial<Input>>({});
  const [show, reveal] = useState(false);
  const [expired, expire] = useState(() => Date.now() >= meta.expires);
  useEffect(() => {
    const timer = setTimeout(() => expire(true), Math.max(0, meta.expires - Date.now()));
    return () => clearTimeout(timer);
  }, [meta.expires]);
  if (expired || !valid()) return <p>已失效，请重新查证。</p>;
  const { preview, conflicts } = compare(base, local, delta);
  const merged = { ...preview, ...picks };
  return (
    <section>
      <small>
        {meta.device} · {new Date(meta.at).toISOString()} · 基础修订 {meta.baseRevision} · 副本{" "}
        {meta.copyRevision}
      </small>
      {conflicts.map((field) => (
        <fieldset key={field}>
          <legend>{field === "unknowns" ? "待核问题" : "跟进人"}有冲突</legend>
          {[local[field], delta[field]!].map((v, i) => (
            <label key={v}>
              <input
                type="radio"
                name={field}
                checked={picks[field] === v}
                onChange={() => {
                  pick({ ...picks, [field]: v });
                  reveal(false);
                }}
              />
              {i ? "异端" : "本机"} · {v}
            </label>
          ))}
        </fieldset>
      ))}
      <button disabled={conflicts.some((k) => picks[k] === undefined)} onClick={() => reveal(true)}>
        预览合并结果
      </button>
      {show && (
        <>
          <output>
            {merged.follow_up_owner} · {merged.unknowns}
          </output>
          <button onClick={() => (Date.now() < meta.expires && valid() ? onRestore(merged) : expire(true))}>仅恢复到本机输入</button>
        </>
      )}
    </section>
  );
}
