"use client";

import { useEffect, useRef, useState } from "react";
import { CommercialApiError, commercialRequest } from "@/lib/api/commercial";
import { EvidenceReader } from "./evidence-reader";
import { Field, Notice, buttonClass, fieldClass, secondaryClass } from "./ui";
import {
  type AuthBoundary,
  useCommercialAction,
} from "./use-commercial-action";

type Props = AuthBoundary & {
  token: string;
  sourceId: string;
  spaceId: string;
};
type Upload = { filename: string; content_base64: string };
type Preview = {
  headers: Record<string, string>;
  source_revision: number;
  sha256: string;
  segments: { index: number; locator: string; text: string }[];
};
type Receipt = {
  signal_id: string;
  revision_id: string;
  version: number;
  selected: number[];
  captured: number;
};

async function readFile(file: File): Promise<Upload> {
  if (file.size > 131072 || file.size === 0)
    throw Error("请选择不超过 128 KiB 的非空文件。");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (const value of bytes) binary += String.fromCharCode(value);
  return { filename: file.name, content_base64: btoa(binary) };
}

export function MaterialIntake({ token, sourceId, spaceId, ...auth }: Props) {
  const { perform, error, busy } = useCommercialAction(auth);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [permission, setPermission] = useState("");
  const [feedback, setFeedback] = useState("");
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const source =
    "/api/intelligence/sources/" + encodeURIComponent(sourceId) + "/material-";
  const generation = useRef(0);
  useEffect(() => {
    function hide() {
      if (!document.hidden) return;
      generation.current++;
      setPreview(null);
      setSelected([]);
      setReceipt(null);
      setTitle("");
      setFeedback("");
    }
    document.addEventListener("visibilitychange", hide);
    return () => document.removeEventListener("visibilitychange", hide);
  }, []);
  async function parseFile() {
    if (!file) return;
    const request = ++generation.current;
    setFeedback("");
    setPreview(null);
    setReceipt(null);
    setSelected([]);
    const result = await perform(async () => {
      try {
        return await commercialRequest<Preview>(source + "preview", token, {
          method: "POST",
          body: JSON.stringify(await readFile(file)),
        });
      } catch (failure) {
        if (
          request === generation.current &&
          failure instanceof CommercialApiError &&
          failure.status === 422
        )
          setFeedback(
            file.name.toLowerCase().endsWith(".vtt")
              ? "字幕无法解析。请检查 WEBVTT 标题、空行以及每段的起止时间。"
              : "邮件无法解析。请检查邮件头、正文字符集和可读的纯文本段落。",
          );
        throw failure;
      }
    });
    if (result && generation.current === request) {
      setPreview(result.value);
      setTitle(result.value.headers.Subject || file.name);
    }
  }
  async function commit() {
    if (!file || !preview) return;
    const request = generation.current;
    const result = await perform(async () =>
      commercialRequest<Receipt>(source + "import", token, {
        method: "POST",
        body: JSON.stringify({
          ...(await readFile(file)),
          title,
          url,
          authorization_ref: permission,
          selected,
          expected_sha256: preview.sha256,
          expected_source_revision: preview.source_revision,
        }),
      }),
    );
    if (request !== generation.current) return;
    if (result) setReceipt(result.value);
    else {
      setPreview(null);
      setSelected([]);
      setReceipt(null);
    }
  }
  return (
    <details className="mt-4">
      <summary>邮件与字幕取证</summary>
      <section aria-label="逐段核准资料" className="mt-3 space-y-3">
        <Field label="选择 EML 或 WebVTT 文件（最多 128 KiB）">
          <input
            type="file"
            accept=".eml,.vtt"
            onChange={(e) => {
              generation.current++;
              setPreview(null);
              setReceipt(null);
              setSelected([]);
              setTitle("");
              const next = e.target.files?.[0] ?? null;
              setFile(next);
              setFeedback(
                next && next.size > 131072 ? "文件超过 128 KiB。" : "",
              );
            }}
          />
        </Field>
        <button
          className={secondaryClass}
          disabled={busy || !file || !!feedback}
          onClick={parseFile}
        >
          预览文件段落
        </button>
        <Notice error={feedback || error} />
        {preview && (
          <>
            {Object.keys(preview.headers).length > 0 && (
              <dl>
                {Object.entries(preview.headers).map(([k, v]) => (
                  <div key={k}>
                    <dt>
                      {{ Subject: "主题", From: "发件人", Date: "邮件日期" }[k]}
                    </dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            <fieldset>
              <legend>选择同意写入本来源的段落</legend>
              {preview.segments.map((part) => (
                <label className="block border-b py-2" key={part.index}>
                  <input
                    type="checkbox"
                    checked={selected.includes(part.index)}
                    onChange={(e) => {
                      setReceipt(null);
                      setSelected(
                        e.target.checked
                          ? [...selected, part.index]
                          : selected.filter((i) => i !== part.index),
                      );
                    }}
                  />
                  <strong className="ml-2">{part.locator}</strong>
                  <span className="block whitespace-pre-wrap">{part.text}</span>
                </label>
              ))}
            </fieldset>
            <Field label="归档标题">
              <input
                className={fieldClass}
                maxLength={400}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </Field>
            <Field label="此份材料的授权出处网址">
              <input
                className={fieldClass}
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
            </Field>
            <Field label="选段授权依据">
              <input
                className={fieldClass}
                maxLength={400}
                value={permission}
                onChange={(e) => setPermission(e.target.value)}
              />
            </Field>
            <button
              className={buttonClass}
              disabled={
                busy ||
                !selected.length ||
                !title.trim() ||
                !url.trim() ||
                !permission.trim()
              }
              onClick={commit}
            >
              核准并归档选段
            </button>
          </>
        )}
        {receipt && (
          <div role="status">
            <p>
              {receipt.captured ? "已归档" : "已存在相同修订"} · 第{" "}
              {receipt.version} 版 · {receipt.selected.length} 段
            </p>
            <EvidenceReader
              token={token}
              spaceId={spaceId}
              {...auth}
              signalId={receipt.signal_id}
              revisionId={receipt.revision_id}
              context="核准资料"
              label="打开已归档原文"
            />
          </div>
        )}
      </section>
    </details>
  );
}
