"use client";
import styles from "./r20-project.module.css";
import { useSkillField, type SkillRef, type SkillTarget } from "./skill-field";
import { type ReactNode, type FormEvent, useEffect, useId, useRef, useState } from "react";
import { buttonClass, Field, fieldClass } from "./ui";
import {
  useWorkspaceNavigation,
  useWorkspaceUnsaved,
} from "./workspace-navigation";

export class ProjectFieldError extends Error {
  constructor(
    readonly field: string,
    message: string,
  ) {
    super(message);
  }
}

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
  recovery?: { label: string; run: () => void };
}
export function ProjectForm({
  fields,
  submit,
  busy,
  send,
  disclosure,
  draft,
  skill,
  beforeFields,
}: {
  skill?: SkillTarget;
  beforeFields?: ReactNode;
  fields: ProjectField[];
  submit: string;
  busy: boolean;
  disclosure?: string;
  draft?: {
    values: Record<string, string>;
    change: (values: Record<string, string>) => void;
  };
  send: (data: Record<string, string>, skillRef?:SkillRef) => Promise<boolean>;
}) {
  const [localEdits, setLocalEdits] = useState<Record<string, string>>({});
  const edits = draft?.values ?? localEdits;
  const setEdits = draft?.change ?? setLocalEdits;
  const [problem, setProblem] = useState("");
  const [fieldError, setFieldError] = useState<ProjectFieldError | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const failureRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (failed) failureRef.current?.focus();
  }, [failed]);
  useEffect(() => {
    if (!fieldError || busy || saving) return;
    const field = formRef.current?.elements.namedItem(fieldError.field);
    if (field instanceof HTMLElement) field.focus();
  }, [fieldError, busy, saving]);
  const formId = useId();
  const submitting = useRef(false);
  const { modern } = useWorkspaceNavigation();
  const adoption = useSkillField(skill);
  const manual = (f:ProjectField) => edits[f.key] ?? f.initial ?? "";
  const valueFor = (f: ProjectField) => skill?.field === f.key ? adoption.text ?? manual(f) : manual(f);
  const required = fields.filter(f=>f.required);
  const missing = required.filter(f=>!valueFor(f).trim());
  const firstMissing = missing[0];
  function focusNext() {
    const field = formRef.current?.elements.namedItem(firstMissing.key);
    if(field instanceof HTMLElement) {
      field.focus({preventScroll:true});
      field.scrollIntoView?.({block:"center"});
    }
  }
  useWorkspaceUnsaved(fields.some((f) => valueFor(f) !== (f.initial ?? "")));

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting.current || busy || !adoption.allowSave()) return;
    const form = e.currentTarget;
    if (firstMissing) {
      setProblem(firstMissing.key);
      focusNext();
      return;
    }
    if (!form.reportValidity()) return;
    const data = Object.fromEntries(
      fields.map((f) => [f.key, valueFor(f).trim()]),
    );
    setFailed(false);
    setFieldError(null);
    submitting.current = true;
    setSaving(true);
    try {
      const saved = adoption.pin ? await send(data,adoption.pin) : await send(data);
      if (saved) {
        if(skill)adoption.reset();
        setEdits({});
        setProblem("");
      } else {
        if(adoption.pin)adoption.hide();
        setFailed(true);
      }
    } catch (error) {
      if (!(error instanceof ProjectFieldError)) throw error;
      setFieldError(error);
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  const editor = (
    <form
      className="cu-project-form my-3 space-y-3"
      onSubmit={save}
      ref={formRef}
      noValidate={modern}
      aria-busy={busy || saving}
    >
      {modern && required.length >= 3 && <div className={styles.completion}>
        <span>必填项 {required.length - missing.length} / {required.length}</span>
        <progress aria-label="已填写必填项" value={required.length-missing.length} max={required.length} />
        {firstMissing && <button type="button" disabled={busy || saving || adoption.blocked} onClick={focusNext}>
          定位待填项 · {firstMissing.label}
        </button>}
      </div>}
      <fieldset disabled={busy || saving} className="grid gap-3 sm:grid-cols-2">
        {beforeFields}
        {fields.map((f) => {
          const value = valueFor(f);
          const isTarget = skill?.field === f.key;
          const serverError =
            fieldError?.field === f.key ? fieldError.message : "";
          const invalid = !!serverError || (problem === f.key && !value.trim());
          const attrs = {
            "aria-label": f.label,
            name: f.key,
            required: f.required,
            disabled: isTarget && adoption.masked,
            "aria-invalid": invalid || undefined,
            "aria-describedby": invalid ? formId + "-" + f.key : undefined,
          };
          const change = (v: string) => {
            if (isTarget && adoption.pin) adoption.edit(v);
            else setEdits({ ...edits, [f.key]: v });
            if (serverError) setFieldError(null);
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
              {isTarget && adoption.controls(manual(f))}
              {invalid && (
                <p
                  role="alert"
                  className="cu-field-error"
                  id={formId + "-" + f.key}
                >
                  {serverError || "请填写" + f.label + "。"}
                  {serverError && f.recovery && (
                    <button
                      type="button"
                      className="underline"
                      onClick={f.recovery.run}
                    >
                      {f.recovery.label}
                    </button>
                  )}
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
        disabled={busy || saving || adoption.blocked || (!modern && !!firstMissing)}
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
