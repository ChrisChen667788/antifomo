"use client";
import { useState } from "react";
import { CommercialWorkspace } from "./commercial-workspace";
import { createPreviewApis } from "./preview-fixtures";

/** The preview injects four in-memory adapters; it never uses the live API. */
export function CommercialPreview() {
  const [preview] = useState(createPreviewApis);
  return <CommercialWorkspace {...preview} previewMode />;
}
