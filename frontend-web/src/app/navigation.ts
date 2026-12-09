import { useEffect, useState } from "react";

export const sectionIds = ["overview", "chat", "agents", "analytics", "documents", "settings"] as const;
export type Section = typeof sectionIds[number];

interface Route {
  section: Section;
  detail?: string;
  workspace?: string;
}

const detailKeys: Partial<Record<Section, string>> = {chat: "conversation", agents: "report", documents: "preview"};

function readRoute(): Route {
  const params = new URLSearchParams(window.location.search);
  const requested = params.get("page");
  const section = sectionIds.find((id) => id === requested) ?? "overview";
  const key = detailKeys[section];
  const detail = key ? params.get(key) || undefined : undefined;
  return {section, detail, workspace: detail ? params.get("workspace") || undefined : undefined};
}

export function useNavigation() {
  const [route, setRoute] = useState(readRoute);
  useEffect(() => {
    const onPop = () => setRoute(readRoute());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  function navigate(section: Section, detail?: string, workspace?: string, replace = false) {
    const url = new URL(window.location.href);
    if (section === "overview") url.searchParams.delete("page");
    else url.searchParams.set("page", section);
    for (const key of Object.values(detailKeys)) url.searchParams.delete(key);
    url.searchParams.delete("workspace");
    const detailKey = detailKeys[section];
    if (detailKey && detail) {
      url.searchParams.set(detailKey, detail);
      if (workspace) url.searchParams.set("workspace", workspace);
    }
    if (url.href === window.location.href) return;
    if (replace) window.history.replaceState(null, "", url);
    else window.history.pushState(null, "", url);
    if (readRoute().section !== route.section) window.scrollTo(0, 0);
    setRoute(readRoute());
  }

  return {route, navigate};
}
