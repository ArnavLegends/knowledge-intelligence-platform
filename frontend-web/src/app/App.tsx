import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, BookOpen, Bot, ChevronLeft, ChevronRight, CircuitBoard, Cpu, House, LayoutDashboard, MessageSquare, Moon, Settings, Sun } from "lucide-react";
import { ErrorMessage, PageTitle } from "../components/ui";
import { SystemStatus } from "../components/SystemStatus";
import { WorkspaceControls } from "../components/WorkspaceControls";
import { AgentStudio } from "../features/AgentStudio";
import { DataIntelligence } from "../features/DataIntelligence";
import { DocumentLibrary } from "../features/DocumentLibrary";
import { KnowledgeChat } from "../features/KnowledgeChat";
import { Overview } from "../features/Overview";
import { kipApi } from "../services/api";
import { useWorkspace } from "../services/workspace";
import type { CapabilitiesResponse, WorkspaceCredentials } from "../types/api";

const sections = [
  {id: "overview", title: "Overview", short: "Overview", icon: LayoutDashboard},
  {id: "chat", title: "Knowledge Chat", short: "Chat", icon: MessageSquare},
  {id: "agents", title: "Agent Studio", short: "Agents", icon: Bot},
  {id: "analytics", title: "Data Intelligence", short: "Data", icon: BarChart3},
  {id: "documents", title: "Document Library", short: "Library", icon: BookOpen},
  {id: "settings", title: "Settings & System", short: "Settings", icon: Settings},
] as const;
type Section = typeof sections[number]["id"];

export function App() {
  const workspace = useWorkspace();
  const qc = useQueryClient();
  const [section, setSection] = useState<Section>("overview");
  const [dark, setDark] = useState(() => localStorage.getItem("kip_theme") !== "light");
  const [collapsed, setCollapsed] = useState(false);
  const caps = useQuery({queryKey: ["capabilities"], queryFn: kipApi.capabilities});
  const health = useQuery({queryKey: ["health"], queryFn: kipApi.health, refetchInterval: 30000, retry: false});
  const workspaceId = workspace.active?.workspace_id;

  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("kip_theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => () => {
    if (workspaceId) qc.removeQueries({queryKey: ["workspace", workspaceId]});
  }, [qc, workspaceId, workspace.revision]);

  function navigate(next: Section) {
    if (next !== section) window.scrollTo(0, 0);
    setSection(next);
  }

  const healthy = health.data?.status === "healthy" && !health.isError;
  const title = sections.find((item) => item.id === section)?.title;

  return <div className={`shell ${collapsed ? "collapsed" : ""}`}>
    <aside className="sidebar">
      <button className="brand" onClick={() => navigate("overview")} aria-label="KIP overview"><span className="brand-mark"><CircuitBoard size={22} /></span><span className="nav-text"><strong>KIP</strong><small>Knowledge Intelligence Platform</small></span></button>
      <p className="nav-text sidebar-tagline">Retrieve. Reason. Verify. Deliver.</p>
      <nav className="desktop-nav" aria-label="Main navigation">
        {sections.map(({id, title, icon: Icon}) => <button key={id} onClick={() => navigate(id)} aria-current={section === id ? "page" : undefined} title={title}><Icon size={19} /><span className="nav-text">{title}</span></button>)}
      </nav>
      <div className="sidebar-footer">
        <div className="sidebar-current nav-text">
          <span className="muted">Current workspace</span>
          <button className="sidebar-workspace" aria-label="Manage current workspace" onClick={() => navigate("settings")}>
            <span className={`dot ${workspace.active ? "online" : ""}`} />
            <span>{workspace.active?.name ?? "Connect workspace"}</span><ChevronRight size={15} />
          </button>
        </div>
        <div className="spread sidebar-meta"><span className="nav-text muted">{caps.data && `KIP v${caps.data.app_version}`}</span><button className="icon-button desktop-only" aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} onClick={() => setCollapsed(!collapsed)}><ChevronLeft size={18} className={collapsed ? "rotate-180" : ""} /></button></div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumbs" aria-label="Current location"><House size={16} /><span>Workspace</span><ChevronRight size={14} /><strong>{title}</strong></div>
        <button className="mobile-brand" aria-label="KIP overview" onClick={() => navigate("overview")}><span className="brand-mark"><CircuitBoard size={19} /></span><strong>KIP</strong></button>
        <div className="actions topbar-actions">
          {healthy && <span className="health-pill"><span className="dot online" /> API available</span>}
          <button className="workspace-button button" onClick={() => navigate("settings")}><span className={`dot ${workspace.active ? "online" : ""}`} /> <span>{workspace.active?.name ?? "Connect workspace"}</span><ChevronRight size={14} /></button>
          <button className="icon-button" title="Switch appearance" aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} onClick={() => setDark(!dark)}>{dark ? <Sun size={20} /> : <Moon size={20} />}</button>
        </div>
      </header>
      <main>
        {section === "settings" ? <section className="stack">
          <PageTitle title="Settings & System" description="Manage workspace access and see the currently configured services." />
          <div className="settings-grid">
            <div className="panel stack"><h2 className="section-title"><BookOpen size={19} /> Workspace access</h2><WorkspaceControls workspace={workspace} canCreate={Boolean(caps.data?.local_provisioning_enabled)} /></div>
            <div className="stack">
              <div className="panel stack"><h2 className="section-title"><Cpu size={19} /> System &amp; models</h2><SystemStatus caps={caps.data} healthy={healthy} /><ErrorMessage>{caps.error?.message}</ErrorMessage></div>
              <div className="panel spread"><div><h2 className="section-title"><Sun size={19} /> Appearance</h2><p className="muted">{dark ? "Dark" : "Light"} theme</p></div><button className="button" onClick={() => setDark(!dark)}>Use {dark ? "light" : "dark"} theme</button></div>
            </div>
          </div>
        </section> : workspace.active ? <WorkspaceViews key={`${workspace.active.workspace_id}:${workspace.revision}`} workspaceId={workspace.active.workspace_id} section={section} dark={dark} caps={caps.data} navigate={navigate} healthy={healthy} /> : <section className="welcome stack">
          <div className="welcome-intro"><span className="brand-mark"><CircuitBoard size={27} /></span><h1>Welcome to KIP</h1><p className="muted">Open a workspace to retrieve answers, review evidence and analyze documents.</p></div>
          {workspace.busy && <p role="status">Checking workspace access…</p>}
          <div className="panel stack"><h2>Workspace access</h2><WorkspaceControls workspace={workspace} canCreate={Boolean(caps.data?.local_provisioning_enabled)} /></div>
        </section>}
      </main>
    </div>
    <nav className="mobile-nav" aria-label="Mobile navigation">
      {sections.map(({ id, title, short, icon: Icon }) => <button type="button" key={id} aria-label={title} aria-current={section === id ? "page" : undefined} onClick={() => navigate(id)}>
        <Icon size={19} /><span>{short}</span>
      </button>)}
    </nav>
  </div>;
}

function WorkspaceViews({workspaceId, section, dark, caps, navigate, healthy}: {workspaceId: string; section: Section; dark: boolean; caps?: CapabilitiesResponse; navigate: (section: Section) => void; healthy: boolean}) {
  const credentials: WorkspaceCredentials = {workspaceId, workspaceToken: ""};
  const documents = useQuery({queryKey: ["workspace", workspaceId, "documents"], queryFn: ({signal}) => kipApi.listDocuments(credentials, signal)});
  if (documents.isPending) return <p role="status" className="panel">Loading workspace documents…</p>;
  if (documents.isError) return <div className="panel stack"><ErrorMessage>{documents.error.message}</ErrorMessage><div className="actions"><button className="button" onClick={() => void documents.refetch()}>Retry</button><button className="button" onClick={() => navigate("settings")}>Workspace settings</button></div></div>;
  const docs = documents.data;
  const ready = docs.filter((doc) => !doc.status || ["indexed", "active", "ready"].includes(doc.status));
  if (section === "chat") return <KnowledgeChat docs={ready} credentials={credentials} />;
  if (section === "agents") return <AgentStudio docs={ready} credentials={credentials} dark={dark} />;
  if (section === "analytics") return <DataIntelligence docs={ready} credentials={credentials} dark={dark} />;
  if (section === "documents") return <DocumentLibrary docs={docs} credentials={credentials} caps={caps} refresh={() => void documents.refetch()} />;
  return <Overview docs={docs} credentials={credentials} caps={caps} navigate={navigate} healthy={healthy} />;
}

