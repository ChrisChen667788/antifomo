"use client";

import { useState } from "react";
import { get, type Copy, type Desk, type Submit } from "./v3-volumes-data";
import styles from "./v3-volumes.module.css";

function localInput(iso: string) {
  const time = new Date(iso);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 19);
}

type Props = {
  desk: Desk;
  t: Copy;
  submit: Submit;
  name: (id: string) => string;
};

export function LotAccess({ desk, t, submit, name }: Props) {
  const policy = desk.lot_access;
  const current = policy?.grants?.filter((grant) => grant.active) ?? [];
  const retired = (policy?.grants?.length ?? 0) - current.length;
  const [members, change] = useState<
    Record<string, { lots: string[]; expires: string }>
  >(() =>
    Object.fromEntries(
      current.map((grant) => [
        grant.user_id,
        { lots: grant.lots, expires: localInput(grant.expires) },
      ]),
    ),
  );
  const enabled = Object.entries(members).filter(([, m]) => m.lots.length > 0);
  const earliest = desk.as_of ? localInput(desk.as_of) : undefined;
  return (
    <form
      className={styles.stack}
      onSubmit={submit((fields) => ({
        action: "lot_access",
        grants: enabled.map(([user_id, { lots, expires }]) => ({
          user_id,
          lots,
          expires: new Date(expires).toISOString(),
        })),
        reason: get(fields, "reason"),
      }))}
    >
      <h4>
        {policy?.restricted
          ? t("按标包限制访问", "Restricted by lot")
          : t("当前按项目岗位开放", "Currently open to project roles")}
      </h4>
      <p>
        {t(
          "保存后，负责人可访问全部标包。其他成员只能在有效期内处理勾选的标包，原岗位权限仍然适用。新标包默认仅负责人可见。",
          "Managers retain all lots. Other members can access checked lots only until expiry, within their existing roles. New lots are manager-only.",
        )}
      </p>
      {retired > 0 && (
        <p className={styles.alert}>
          {t(
            "已失效授权不会自动续期",
            "Inactive grants will not be renewed automatically",
          )}{" "}
          · {retired}
        </p>
      )}
      {(policy?.eligible ?? []).map((id) => {
        const member = members[id] ?? { lots: [], expires: "" };
        const set = (update: Partial<typeof member>) =>
          change((old) => ({ ...old, [id]: { ...member, ...update } }));
        return (
          <fieldset className={styles.group} key={id}>
            <legend>
              {name(id)} · {member.lots.length}/{desk.volumes.length}
            </legend>
            <div className={styles.grid}>
              {desk.volumes.map((v) => (
                <label key={v.id} className={styles.check}>
                  <input
                    type="checkbox"
                    checked={member.lots.includes(v.lot)}
                    onChange={(event) =>
                      set({
                        lots: event.currentTarget.checked
                          ? [...member.lots, v.lot]
                          : member.lots.filter((lot) => lot !== v.lot),
                      })
                    }
                  />
                  {v.lot} · {v.title}
                </label>
              ))}
            </div>
            {member.lots.length > 0 && (
              <label>
                {t("访问截止（本地时间）", "Access until (local time)")}
                <input
                  type="datetime-local"
                  required
                  step={1}
                  min={earliest}
                  value={member.expires}
                  onChange={(event) =>
                    set({ expires: event.currentTarget.value })
                  }
                />
              </label>
            )}
          </fieldset>
        );
      })}
      <label>
        {t("授权或回收理由", "Reason for the access change")}
        <input required minLength={3} maxLength={650} name="reason" />
      </label>
      <p role="status">
        {enabled.length
          ? t(
              `保存后另有 ${enabled.length} 位成员可访问所选标包`,
              `${enabled.length} other members will have access to selected lots`,
            )
          : t(
              "保存后仅项目负责人可访问",
              "Only project managers will retain access",
            )}
      </p>
      <label className={styles.check} key={JSON.stringify(enabled)}>
        <input type="checkbox" required />
        {t(
          "已核对完整名单。保存会替换现行授权并清除旧阅读位置。",
          "I reviewed the full list. Saving replaces current grants and clears previous reading positions.",
        )}
      </label>
      <button className="primary">
        {t("保存标包授权", "Save lot permissions")}
      </button>
    </form>
  );
}
