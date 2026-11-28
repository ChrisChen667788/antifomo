"use client";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { buttonClass, Field, fieldClass } from "./ui";
import {
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";

export interface ProjectField {
  key: string;
  label: string;
  kind?: "textarea" | "date" | "number" | "datetime-local";
  options?: readonly (readonly [string, string])[];
  required?: boolean;
  initial?: string;
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
}
export function ProjectForm({
  fields,
  submit,
  busy,
  send,
  disclosure,
  draft,
}: {
  fields: ProjectField[];
  submit: string;
  busy: boolean;
  disclosure?: string;
  draft?: { values: Record<string, string>; change: (values: Record<string, string>) => void };
  send: (data: Record<string, string>) => Promise<boolean>;
}) {
  const [localEdits, setLocalEdits] = useState<Record<string, string>>({});
  const edits = draft?.values ?? localEdits;
  const setEdits = draft?.change ?? setLocalEdits;
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const failureRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (failed) failureRef.current?.focus();
  }, [failed]);
  const formId = useId();
  const submitting = useRef(false);
  const { modern } = useWorkspaceNavigation();
  const valueFor = (f: ProjectField) => edits[f.key] ?? f.initial ?? "";
  const firstMissing = fields.find((f) => f.required && !valueFor(f).trim());
  useWorkspaceUnsaved(fields.some((f) => valueFor(f) !== (f.initial ?? "")));

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting.current || busy) return;
    const form = e.currentTarget;
    if (firstMissing) {
      setProblem(firstMissing.key);
      const field = form.elements.namedItem(firstMissing.key);
      if (field instanceof HTMLElement) field.focus();
      return;
    }
    if (!form.reportValidity()) return;
    const data = Object.fromEntries(
      fields.map((f) => [f.key, valueFor(f).trim()]),
    );
    setFailed(false);
    submitting.current = true;
    setSaving(true);
    try {
      if (await send(data)) {
        setEdits({});
        setProblem("");
      } else {
        setFailed(true);
      }
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  const editor = (
    <form
      className="cu-project-form my-3 space-y-3"
      onSubmit={save}
      noValidate={modern}
      aria-busy={busy || saving}
    >
      <fieldset disabled={busy || saving} className="grid gap-3 sm:grid-cols-2">
        {fields.map((f) => {
          const value = edits[f.key] ?? f.initial ?? "";
          const invalid = problem === f.key && !value.trim();
          const attrs = {
            "aria-label": f.label,
            name: f.key,
            required: f.required,
            "aria-invalid": invalid || undefined,
            "aria-describedby": invalid ? formId + "-" + f.key : undefined,
          };
          const change = (v: string) => {
            setEdits({ ...edits, [f.key]: v });
            if (problem === f.key && v.trim()) setProblem("");
          };
          return (
            <div
              key={f.key}
              className={f.kind === "textarea" ? "sm:col-span-2" : ""}
            >
              <Field label={f.label} requiredMark={modern && f.required}>
                {f.options ? (
                  <select
                    {...attrs}
                    className={fieldClass}
                    value={value}
                    onChange={(e) => change(e.target.value)}
                  >
                    <option value="">请选择</option>
                    {f.options.map(([k, l]) => (
                      <option value={k} key={k}>
                        {l}
                      </option>
                    ))}
                  </select>
                ) : f.kind === "textarea" ? (
                  <textarea
                    className={fieldClass}
                    {...attrs}
                    placeholder={f.placeholder}
                    value={value}
                    onChange={(e) => change(e.target.value)}
                  />
                ) : (
                  <input
                    className={fieldClass}
                    {...attrs}
                    type={f.kind ?? "text"}
                    min={f.min}
                    max={f.max}
                    step={f.step}
                    placeholder={f.placeholder}
                    value={value}
                    onChange={(e) => change(e.target.value)}
                  />
                )}
              </Field>
              {invalid && (
                <p
                  role="alert"
                  className="cu-field-error"
                  id={formId + "-" + f.key}
                >
                  请填写{f.label}。
                </p>
              )}
            </div>
          );
        })}
      </fieldset>
      {modern && failed && (
        <p
          className="cu-field-error"
          tabIndex={-1}
          ref={failureRef}
          role="status"
        >
          办理未完成，已保留填写内容。请核对本页的办理提示。
        </p>
      )}
      <button
        className={buttonClass}
        disabled={busy || saving || (!modern && !!firstMissing)}
      >
        {submit}
      </button>
    </form>
  );
  return modern && disclosure ? (
    <details className="cu-form-disclosure">
      <summary>{disclosure}</summary>
      {editor}
    </details>
  ) : (
    editor
  );
}
