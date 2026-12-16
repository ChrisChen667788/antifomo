"use client";
import { ProjectForm } from "./project-form";
import { post } from "./r8-radar-ui";
import { Notice } from "./ui";
import {
  type AuthBoundary,
  useCommercialAction,
  useIdempotency,
} from "./use-commercial-action";
import type { ProjectProps } from "./project-tools";
const states = { pending: "待回访", verified: "已验证", reopen: "需重开" };
export type Verification = {
  status: keyof typeof states;
  observation?: string;
};
export type Callback = {
  decision_id: string;
  decision_revision: number;
  citation_revision: number;
  choice: "investigate" | "schedule" | "defer";
  review_on: string;
  alternative: string;
  verify: string;
  result: Verification;
};
export function ReturnVisit({
  data,
  props,
  path,
  reload,
}: {
  data: Callback;
  props: ProjectProps;
  path: string;
  reload: () => Promise<void>;
}) {
  const cmd = useCommercialAction(props),
    key = useIdempotency();
  return (
    <article className="cu-project-card space-y-2 p-3">
      <h4>
        产品回传 ·{" "}
        {
          { investigate: "进一步验证", schedule: "纳入排期", defer: "暂缓" }[
            data.choice
          ]
        }{" "}
        · {states[data.result.status]}
      </h4>
      <p>替代步骤 · {data.alternative}</p>
      <p>
        原场景复验 · {data.verify} · {data.review_on} 前反馈
      </p>
      <p>内部排期不构成客户承诺。{data.result.observation}</p>
      {data.result.status === "pending" && (
        <ProjectForm
          fields={[
            {
              key: "solved",
              label: "现场复验",
              required: true,
              options: [
                ["yes", "原问题已解决"],
                ["no", "仍不适用，重开本项"],
              ],
            },
            { key: "observation", label: "实际观察与剩余问题", required: true },
          ]}
          busy={cmd.busy}
          submit="提交原场景复验"
          send={async (values) => {
            const { decision_id, decision_revision, citation_revision } = data;
            const body = {
              decision_id,
              decision_revision,
              citation_revision,
              observation: values.observation,
              solved: values.solved === "yes",
            };
            const done = await cmd.perform(() =>
              post(path, props.token, {
                ...body,
                idempotency_key: key([path, body]),
              }),
            );
            if (done) await reload();
            return !!done;
          }}
        />
      )}
      <Notice error={cmd.error} />
    </article>
  );
}
export function ReviewDraft({
  auth,
  token,
  path,
  basis,
  revision,
  cid,
  result,
}: {
  auth: AuthBoundary;
  token: string;
  path: string;
  basis: string;
  revision: number;
  cid: string;
  result: Verification;
}) {
  const cmd = useCommercialAction(auth),
    key = useIdempotency();
  return (
    <>
      <p>
        原现场 · {states[result.status]} {result.observation}
      </p>
      {result.status === "verified" && (
        <details>
          <summary>整理为本地经验草稿</summary>
          <p>
            手填脱敏方法，只在本项目另行审阅。审批前不可检索，依据变化后停用。
          </p>
          <ProjectForm
            fields={Object.entries({
              role: "适用岗位",
              applies: "适用情形",
              steps: "通用步骤",
              stop: "停止或转人工的条件",
              handoff: "交给下一岗的产物",
              counterexample: "方法反例",
            }).map(([key, label]) => ({ key, label, required: true }))}
            busy={cmd.busy}
            submit="送独立审阅"
            send={async (values) => {
              const body = {
                ...values,
                basis,
                citation_id: cid,
                expected_revision: revision,
              };
              const done = await cmd.perform(() =>
                post<{ review_id: string }>(path, token, {
                  ...body,
                  idempotency_key: key([path, body]),
                }),
              );
              if (done)
                cmd.setMessage(
                  "已送独立审阅 · " + done.value.review_id.slice(0, 8),
                );
              return !!done;
            }}
          />
          <Notice error={cmd.error} message={cmd.message} />
        </details>
      )}
    </>
  );
}
