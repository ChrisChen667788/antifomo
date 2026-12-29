import { catalog, sections } from "./r20-project-catalog";
import { canReview } from "./ui";
import type { CommercialSpace } from "@/lib/api/commercial";

const names = {
  slides: "AI presentation studio",
  followupCheck: "Follow-up and cover",
  tenderCheck: "Bid checks",
  evidenceCheck: "Check original sources",
  partnerCheck: "Partner scope",
  deliveryCheck: "Kickoff and retests",
  coachCheck: "Experience and practice",
};
export function reviewLinks(
  space: CommercialSpace,
  project: string,
  en: boolean,
) {
  if (!canReview(space.role) || !project) return [];
  return sections.flatMap((item) => {
    if (!Object.hasOwn(names, item.id)) return [];
    const english = names[item.id as keyof typeof names];
    const detail = catalog[item.id];
    return [
      {
        key: "review/" + item.id,
        group: en ? "Project review" : "项目核对",
        label: en ? english : item.label,
        icon: detail.icon,
        keywords: [english, item.label, detail.aliases, detail.task].join(" "),
        route: {
          tab: "business",
          opportunityId: project,
          section: item.group,
          tool: item.id,
        },
      },
    ];
  });
}
export function preferLanguage(lang: "zh" | "en") {
  try {
    sessionStorage.setItem("af.review.locale", lang);
  } catch {
    /* Optional language preference only. */
  }
}
