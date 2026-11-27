"use client";
import { createContext, useContext } from "react";

const Redesign = createContext(false);
export const WorkbenchEditionProvider = Redesign.Provider;
export function useCommercialRedesign() {
  return useContext(Redesign);
}

// Layout gates affect presentation only. Spaces and all reads still require a team login.
export function redesignEnabled(
  modern: boolean,
  spaceId: string,
  configured?: string,
  layout?: string | null,
) {
  if (!modern || !spaceId || layout === "stable" || layout === "classic")
    return false;
  const spaces = (configured ?? "")
    .split(",")
    .map((value) => value.trim())
    .filter(Boolean);
  return spaces.includes(spaceId) || spaces.includes("*");
}
