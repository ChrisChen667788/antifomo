"use client";
import asset from "./asset-workspace.module.css";
import { CommercialIcon } from "./icons";
import {ConnectorDiagnostics} from "./connector-diagnostics";
import { useState } from "react";
import { CommercialSpace, commercialRequest } from "@/lib/api/commercial";
import { sendJSON } from "@/lib/api/commercial-project";
import { ProjectForm } from "./project-form";
import { AuthBoundary, useCommercialAction, useIdempotency } from "./use-commercial-action";
import { buttonClass, Notice, secondaryClass } from "./ui";

interface Connector {
  revision: number;
  data: {
    provider: string;
    license_ref: string;
    connector_version: string;
    allowed_actions: string[];
    status: string;
    reason: string;
  };
}
export function ConnectorPanel({
  space,
  token,
  ...boundary
}: AuthBoundary & { space: CommercialSpace; token: string }) {
  const [providers, setProviders] = useState<Connector[]>([]);
  const [opened, setOpened] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [provider, setProvider] = useState("memmy");
  const [operations, setOperations] = useState<string[]>([]);
  const { busy, error, perform, message, setMessage } = useCommercialAction(boundary);
  const idem = useIdempotency();
  const base = "/api/commercial/spaces/" + encodeURIComponent(space.space_id) + "/connectors";
  function select(value: string, rows: Connector[]) {
    setProvider(value);
    setOperations(rows.find((r) => r.data.provider === value)?.data.allowed_actions ?? []);
  }
  async function open() {
    const res = await perform(() => commercialRequest<{ items: Connector[] }>(base, token));
    if (res) {
      setProviders(res.value.items);
      select(provider, res.value.items);
      setOpened(true);
    }
  }
  const entry = providers.find((r) => r.data.provider === provider);
  const owner = space.role === "owner";
  return (
    <section className={asset.connector} aria-label="连接器许可">
      <div className={asset.toolbar}>
        <div className={asset.caption}>
          <CommercialIcon name="settings" size={17} />
          <h2>连接器许可</h2>
          <span>Memmy、MemOS 的外部操作范围</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {opened && !collapsed && <button className={secondaryClass} disabled={busy} onClick={() => void open()}>刷新许可</button>}
          <button className={secondaryClass} disabled={busy} aria-expanded={opened && !collapsed}
            onClick={() => opened ? setCollapsed(!collapsed) : void open()}>
            {opened && !collapsed ? "收起许可" : "查看连接器许可"}
          </button>
        </div>
      </div>
      <Notice error={error} message={message} />
      {opened && (
        <div hidden={collapsed} className={asset.permissions}>
          <div className="flex gap-2">
            {["memmy", "memos"].map((k, i) => (
              <button
                key={k}
                aria-pressed={provider === k}
                className={provider === k ? buttonClass : secondaryClass}
                onClick={() => select(k, providers)}
              >
                {["Memmy", "MemOS"][i]}
              </button>
            ))}
          </div>
          <p>
            当前状态 ·{" "}
            {entry
              ? (
                  { enabled: "已开启", disabled: "已关闭", revoked: "已撤销" } as Record<
                    string,
                    string
                  >
                )[entry.data.status]
              : "尚未登记"}
            {entry ? " · " + entry.data.license_ref : ""}
          </p>
          {owner && (
            <>
              <ConnectorDiagnostics key={[token,space.space_id,provider].join(":")} base={base} token={token} provider={provider} spaceId={space.space_id} {...boundary} />
              <fieldset className="flex flex-wrap gap-4">
                <legend>允许的外部操作</legend>
                {[
                  ["search", "检索"],
                  ["publish", "发布"],
                  ["delete", "删除"],
                ].map(([k, v]) => (
                  <label key={k}>
                    <input
                      type="checkbox"
                      checked={operations.includes(k)}
                      onChange={(e) =>
                        setOperations(
                          e.target.checked ? [...operations, k] : operations.filter((x) => x !== k),
                        )
                      }
                    />{" "}
                    {v}
                  </label>
                ))}
              </fieldset>
              <ProjectForm
                key={provider + ":" + entry?.revision}
                busy={busy}
                fields={[
                  {
                    key: "license_ref",
                    label: "许可依据",
                    required: true,
                    initial: entry?.data.license_ref,
                  },
                  {
                    key: "connector_version",
                    label: "连接器版本",
                    required: true,
                    initial: entry?.data.connector_version,
                  },
                  {
                    key: "status",
                    label: "连接器状态",
                    required: true,
                    options: [
                      ["enabled", "开启"],
                      ["disabled", "关闭"],
                      ["revoked", "撤销"],
                    ],
                    initial: entry?.data.status ?? "disabled",
                  },
                  { key: "reason", label: "变更说明", required: true },
                ]}
                submit="保存连接器许可"
                send={async (fields) => {
                  const data = {
                    ...fields,
                    allowed_actions: operations,
                    expected_revision: entry?.revision ?? 0,
                  };
                  const res = await perform(() =>
                    commercialRequest<Connector>(
                      base + "/" + provider,
                      token,
                      sendJSON({ ...data, idempotency_key: idem({ provider, ...data }) }, "PUT"),
                    ),
                  );
                  if (res) {
                    setProviders((prev) => [
                      res.value,
                      ...prev.filter((x) => x.data.provider !== provider),
                    ]);
                    setMessage("许可已更新。");
                  }
                  return !!res;
                }}
              />
            </>
          )}
        </div>
      )}
    </section>
  );
}
