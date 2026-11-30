"use client";
import { useState } from "react";
import { commercialRequest, type CommercialSpace } from "@/lib/api/commercial";
import type { IntelligenceSource } from "@/lib/api/intelligence";
import {
  useCommercialAction,
  type AuthBoundary,
} from "./use-commercial-action";
import { Field, fieldClass, Notice, secondaryClass } from "./ui";

type Column = {
  key: string;
  name: string;
  region: string;
  entry_url: string;
  capabilities: string[];
};

export function OfficialSourceCatalog({
  token,
  space,
  onSaved,
  ...auth
}: AuthBoundary & {
  token: string;
  space: CommercialSpace;
  onSaved: (source: IntelligenceSource) => void;
}) {
  const action = useCommercialAction(auth);
  const [columns, setColumns] = useState<Column[]>([]);
  const [selected, setSelected] = useState("");
  const [basis, setBasis] = useState("");
  const root =
    "/api/commercial/spaces/" +
    encodeURIComponent(space.space_id) +
    "/source-catalog";
  const column = columns.find((item) => item.key === selected);
  async function load(open: boolean) {
    if (!open || columns.length) return;
    const result = await action.perform(() =>
      commercialRequest<Column[]>(root, token),
    );
    if (result) setColumns(result.value);
  }
  async function register() {
    const result = await action.perform(() =>
      commercialRequest<IntelligenceSource>(
        root + "/" + selected + "/register",
        token,
        {
          method: "POST",
          body: JSON.stringify({ authorization_ref: basis.trim() }),
        },
      ),
    );
    if (result) {
      onSaved(result.value);
      setBasis("");
      action.setMessage("栏目已登记，可在赛道监测中选用。");
    }
  }
  return (
    <details
      className="mt-3"
      onToggle={(event) => void load(event.currentTarget.open)}
    >
      <summary>官方栏目目录</summary>
      <div className="mt-3 grid max-w-2xl gap-3">
        <Field label="选择官方栏目">
          <select
            className={fieldClass}
            value={selected}
            onChange={(event) => setSelected(event.target.value)}
          >
            <option value="">请选择</option>
            {columns.map((item) => (
              <option key={item.key} value={item.key}>
                {item.name}
              </option>
            ))}
          </select>
        </Field>
        {column && (
          <>
            <p>
              {column.region} · {column.capabilities.join("、")} ·{" "}
              <a href={column.entry_url} target="_blank" rel="noreferrer">
                查看官方入口
              </a>
            </p>
            {space.role === "owner" && (
              <>
                <Field label="本团队的采集依据">
                  <input
                    className={fieldClass}
                    maxLength={500}
                    value={basis}
                    onChange={(e) => setBasis(e.target.value)}
                  />
                </Field>
                <button
                  type="button"
                  className={secondaryClass}
                  disabled={action.busy || !basis.trim()}
                  onClick={() => void register()}
                >
                  登记此栏目
                </button>
              </>
            )}
          </>
        )}
        <Notice error={action.error} message={action.message} />
      </div>
    </details>
  );
}
