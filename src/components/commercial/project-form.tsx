"use client";
import styles from "./project-form.module.css";
import { CommercialIcon } from "./icons";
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
function PendingWrite({ id }: { id: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 5000);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <span id={id} role="status" className={slow ? styles.waiting : "sr-only"}>
      {slow && <CommercialIcon name="clock" size={16} />}
      {slow ? "仍在等待办理结果，请勿重复提交。" : "正在提交…"}
    </span>
  );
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
  const [failure, setFailure] = useState<"declined" | "unknown" | null>(null);
  const failureRef = useRef<HTMLParagraphElement>(null);
  const focusOnReply = useRef(false);
  useEffect(() => {
    if (saving || busy || !focusOnReply.current || (!failure && !fieldError)) return;
    // A later background refresh must not re-focus an already handled reply.
    focusOnReply.current = false;
    // A slow reply must not pull someone out of another editor or toolbar.
    const active = document.activeElement;
    if (active && active !== document.body && !formRef.current?.contains(active)) return;
    if (fieldError) focusField(fieldError.field);
    else failureRef.current?.focus();
  }, [failure, fieldError, busy, saving]);
  const formId = useId();
  const submitting = useRef(false);
  const { modern } = useWorkspaceNavigation();
  const adoption = useSkillField(skill);
  const manual = (f:ProjectField) => edits[f.key] ?? f.initial ?? "";
  const valueFor = (f: ProjectField) => skill?.field === f.key ? adoption.text ?? manual(f) : manual(f);
  const required = fields.filter(f=>f.required);
  const missing = required.filter(f=>!valueFor(f).trim());
  const firstMissing = missing[0];
  const filled = required.length - missing.length;
  const correction = fields.find(f => f.key === fieldError?.field);
  const target = correction ?? firstMissing;
  const controlId = (key: string) => formId + "-control-" + key;
  function focusField(key: string) {
    const field = formRef.current?.elements.namedItem(key);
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
      focusField(firstMissing.key);
      return;
    }
    if (!form.reportValidity()) return;
    const data = Object.fromEntries(
      fields.map((f) => [f.key, valueFor(f).trim()]),
    );
    setFailure(null);
    setFieldError(null);
    submitting.current = true;
    focusOnReply.current = true;
    setSaving(true);
    try {
      const saved = adoption.pin ? await send(data,adoption.pin) : await send(data);
      if (saved) {
        focusOnReply.current = false;
        if(skill)adoption.reset();
        setEdits({});
        setProblem("");
      } else {
        if(adoption.pin)adoption.hide();
        setFailure("declined");
      }
    } catch (error) {
      if (error instanceof ProjectFieldError && fields.some((f) => f.key === error.field)) {
        setFieldError(error);
      } else {
        // The server may have applied the write. Do not expose a raw exception,
        // replay the request or discard a potentially recoverable local draft.
        if (adoption.pin) adoption.hide();
        setFailure("unknown");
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
      ref={formRef}
      noValidate={modern}
      aria-busy={busy || saving}
    >
      {modern && required.length >= 3 && (
        <div className={styles.completion}>
          <div className={styles.count}>
            <span>必填项 {filled} / {required.length}</span>
            <progress
              aria-label="已填写必填项"
              aria-valuetext={`已填写 ${filled} 项，共 ${required.length} 项`}
              value={filled}
              max={required.length}
            />
          </div>
          {target ? (
            <button
              type="button"
              aria-controls={controlId(target.key)}
              disabled={busy || saving || adoption.blocked}
              onClick={() => focusField(target.key)}
            >
              <CommercialIcon name="focus" size={16} />
              <span>{correction ? "定位待修改项" : "定位待填项"} · {target.label}</span>
            </button>
          ) : (
            <span className={styles.filled} role="status">
              <CommercialIcon name="check" size={16} />
              必填项已填齐
            </span>
          )}
        </div>
      )}
      <fieldset disabled={busy || saving} className={`grid gap-3 sm:grid-cols-2 ${modern ? styles.fields : ""}`}>
        {beforeFields}
        {fields.map((f) => {
          const value = valueFor(f);
          const isTarget = skill?.field === f.key;
          const serverError =
            fieldError?.field === f.key ? fieldError.message : "";
          const invalid = !!serverError || (problem === f.key && !value.trim());
          const attrs = {
            id: controlId(f.key),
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
              data-pending={modern && f.required && !value.trim() || undefined}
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
      {failure && (modern || failure === "unknown") && (
        <p
          className={"cu-field-error " + styles.failure}
          id={formId + "-failure"}
          tabIndex={-1}
          ref={failureRef}
          role="status"
        >
          <CommercialIcon name="warning" size={16} />
          <span>
            {failure === "unknown"
              ? "暂时无法确认办理结果。请先核对记录，避免重复提交。"
              : "办理未完成，已保留填写内容。请核对本页的办理提示。"}
          </span>
        </p>
      )}
      <button
        className={buttonClass + " " + styles.submit}
        aria-busy={saving || undefined}
        aria-describedby={
          saving ? formId + "-pending" :
            failure && (modern || failure === "unknown") ? formId + "-failure" : undefined
        }
        disabled={busy || saving || adoption.blocked || (!modern && !!firstMissing)}
      >
        {submit}
      </button>
    </form>
  );
  // A live status inside an aria-busy form may be deferred until after
  // completion. Keep it adjacent and link it to the original action.
  const controls = (
    <>
      {editor}
      {saving && <PendingWrite id={formId + "-pending"} />}
    </>
  );
  return modern && disclosure ? (
    <details className="cu-form-disclosure">
      <summary>{disclosure}</summary>
      {controls}
    </details>
  ) : (
    controls
  );
}
