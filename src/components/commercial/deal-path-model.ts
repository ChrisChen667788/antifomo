import { seats, type Room } from "./r22-deals-data";

export type Seat = (typeof seats)[number];
export type JointStep = NonNullable<Room["ledger"]["steps"]>[number];

export function isSeat(key: string): key is Seat {
  return seats.some((seat) => seat === key);
}

// Alias overlap is a prompt to check a possible shared contact. The backend
// remains authoritative for permissions, routes and forecast eligibility.
function aliasKey(value: string) {
  return value.normalize("NFKC").trim().replace(/\s+/gu, " ").toLowerCase();
}

function visibleRoute(data: Room, seat: Seat): Seat[] {
  const path = data.paths[seat] ?? [];
  if (
    data.changed ||
    !path.length ||
    !path.every(isSeat) ||
    path.at(-1) !== seat ||
    new Set(path).size !== path.length
  )
    return [];

  // Validate each prefix as well as the destination. Never reconstruct a
  // missing route from a contact's historical referral.
  for (const [index, node] of path.entries()) {
    const entry = data.ledger.seats?.[node];
    const prefix = data.paths[node];
    if (
      !entry?.valid ||
      !entry.alias?.trim() ||
      entry.stance === "veto" ||
      (entry.via !== undefined &&
        entry.via !== (index ? path[index - 1] : null)) ||
      prefix?.length !== index + 1 ||
      prefix.some((id, i) => id !== path[i])
    )
      return [];
  }
  return path;
}

export function buildCommittee(data: Room) {
  const contacts: NonNullable<Room["ledger"]["seats"]> = data.changed
    ? {}
    : (data.ledger.seats ?? {});
  const paths = Object.fromEntries(
    seats.map((seat) => [seat, visibleRoute(data, seat)]),
  ) as Record<Seat, Seat[]>;
  const reachable = seats.filter((k) => paths[k].length);
  const direct = reachable.filter((k) => paths[k].length === 1);
  const vacant = seats.filter((k) => !contacts[k]);
  const paused = seats.filter((k) => contacts[k] && !paths[k].length);
  const source = (k: Seat) => {
    const id = contacts[k]?.span_id;
    const index = id
      ? data.spans.findIndex((s) => s.id === id && s.text.trim())
      : -1;
    return index >= 0 ? index + 1 : null;
  };
  const unconfirmed = (k: Seat) =>
    paths[k]
      .slice(0, -1)
      .filter((other) => contacts[other].stance !== "backing");
  const attention = seats.filter(
    (k) =>
      !paths[k].length ||
      !source(k) ||
      contacts[k].stance !== "backing" ||
      unconfirmed(k).length > 0,
  );
  const sameAlias = (k: Seat, name = contacts[k]?.alias) => {
    const key = name && aliasKey(name);
    return key
      ? seats.filter(
          (other) =>
            other !== k &&
            contacts[other]?.valid &&
            aliasKey(contacts[other].alias) === key,
        )
      : [];
  };
  const aliases = new Set(direct.map((k) => aliasKey(contacts[k].alias)));
  const dependents = (k: Seat) =>
    reachable.filter((other) => k !== other && paths[other].includes(k));
  const introducers = (k: Seat) =>
    reachable.filter((other) => !paths[other].includes(k));
  const receiptImpact = (k: Seat) => {
    const steps = data.ledger.steps ?? [];
    const affected = new Set(
      steps
        .filter((s) => isSeat(s.seat) && paths[s.seat].includes(k) && s.receipt)
        .map((s) => s.id),
    );
    // Steps arrive in urgency order, not dependency order.
    let changed = true;
    while (changed) {
      changed = false;
      for (const s of steps) {
        if (s.depends && affected.has(s.depends) && !affected.has(s.id)) {
          affected.add(s.id);
          changed = true;
        }
      }
    }
    return steps.filter((s) => affected.has(s.id));
  };
  return {
    paths,
    reachable,
    direct,
    vacant,
    paused,
    attention,
    unconfirmed,
    source,
    sameAlias,
    directAliases: aliases.size,
    dependents,
    introducers,
    receiptImpact,
  };
}

export type Committee = ReturnType<typeof buildCommittee>;

// UI preview only. The API checks the saved deadline and permissions again.
export function scheduleBounds(steps: JointStep[], item: JointStep) {
  const parent = steps.find((s) => s.id === item.depends);
  const children = steps
    .filter((s) => s.depends === item.id)
    .sort((a, b) => Date.parse(a.due) - Date.parse(b.due));
  return { parent, children, firstChild: children[0] };
}

export function dependencies(steps: JointStep[], item: JointStep) {
  const byId = new Map(steps.map((step) => [step.id, step]));
  const visited = new Set([item.id]);
  const chain: JointStep[] = [];
  let parent = item.depends;
  while (parent) {
    const step = byId.get(parent);
    if (!step || visited.has(parent)) return { chain: [], incomplete: true };
    visited.add(parent);
    chain.unshift(step);
    parent = step.depends;
  }
  return { chain, incomplete: false };
}
