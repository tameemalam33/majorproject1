import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  Activity, Bell, Building2, CalendarDays, ChevronDown, ChevronsLeft, Clock3, ClipboardList,
  CalendarCheck, FileHeart, Globe2, HeartPulse, House, LayoutDashboard, Menu, Moon, Newspaper, Pill, ScrollText, Settings, ShieldCheck, Sun,
  Stethoscope, UserRound, Users, X,
} from "lucide-react";
import { Button } from "../components/ui";
import { BrandLogo } from "../components/BrandLogo";
import { followLink } from "./navigation";
import { accessibleWorkspaceSections, workspaces, workspacePath, type Role } from "./routes";
import { useProtectedResource } from "../lib/protectedResource";

const icons = {
  overview: LayoutDashboard, doctors: Stethoscope, hospitals: Building2,
  appointments: CalendarDays, vault: ShieldCheck, records: FileHeart,
  prescriptions: Pill, profile: UserRound, settings: Settings, availability: Clock3,
  "access-control": ShieldCheck,
  patients: Users, departments: Building2, nurses: HeartPulse, stories: Newspaper,
  assignments: ClipboardList, schedule: CalendarDays, "patient-care": Activity, notes: FileHeart,
  staff: Users, organizations: Building2, users: Users, verification: ShieldCheck, audit: ScrollText,
  queue: ClipboardList, templates: Pill, notifications: Bell, "follow-ups": CalendarDays,
  "medication-reminders": Pill, "health-trends": Activity, "emergency-profile": ShieldCheck,
  feedback: ClipboardList, complaints: ClipboardList, announcements: Newspaper, "staff-roster": CalendarDays,
  analytics: Activity, "check-in": ClipboardList,
  "platform-access": ShieldCheck,
  cases: ClipboardList, health: Activity,
  "staff-invitations": Users,
  "home-care": House, "home-care-configuration": Settings, "home-care-analytics": Activity,
};

const roleNavigation: Record<Role, { main: string[]; more: string[] }> = {
  PATIENT: { main: ["overview", "doctors", "hospitals", "appointments", "vault", "home-care", "feedback"], more: ["records", "prescriptions", "medication-reminders", "follow-ups", "health-trends", "access-control", "emergency-profile", "profile", "settings"] },
  DOCTOR: { main: ["overview", "appointments", "queue", "patients", "availability", "home-care"], more: ["templates", "staff-roster", "announcements", "profile", "settings", "verification"] },
  NURSE: { main: ["overview", "assignments", "patient-care", "home-care"], more: ["staff-roster", "announcements", "profile", "settings", "verification"] },
  RECEPTIONIST: { main: ["overview", "appointments", "check-in", "home-care", "staff-roster"], more: ["announcements", "settings"] },
  ORGANIZATION_ADMIN: { main: ["overview", "staff", "staff-invitations", "departments", "appointments", "home-care", "profile", "analytics"], more: ["home-care-configuration", "home-care-analytics", "availability", "staff-roster", "announcements", "complaints", "stories", "settings"] },
  SUPER_ADMIN: { main: ["overview", "organizations", "verification", "users", "cases", "stories", "analytics", "health"], more: ["audit", "settings", "announcements", "home-care", "platform-access"] },
};

const roleMarks = {
  PATIENT: HeartPulse, DOCTOR: Stethoscope, NURSE: ClipboardList,
  ORGANIZATION_ADMIN: Building2, RECEPTIONIST: CalendarCheck, SUPER_ADMIN: ShieldCheck,
} satisfies Record<Role, typeof HeartPulse>;

function WorkspaceBrand() {
  return <a className="workspace-brand" href="/" onClick={event => followLink(event)} aria-label="Mediqo home">
    <BrandLogo className="workspace-brand-mark" /><strong>Mediqo</strong>
  </a>;
}

function NotificationNavigationLink({ href, active, close, className }: { href: string; active: boolean; close?: () => void; className?: string }) {
  const resource = useProtectedResource<{ unread_count: number }>("/notifications/?summary=true");
  const count = resource.data?.unread_count ?? 0;
  return <a className={className} href={href} aria-current={active ? "page" : undefined}
    aria-label={count ? `Notifications, ${count} unread` : "Notifications"}
    onClick={event => followLink(event, close)}>
    <Bell size={19} aria-hidden="true" /><span>Notifications</span>
    {count > 0 && <span className="workspace-notification-count" aria-hidden="true">{count > 99 ? "99+" : count}</span>}
  </a>;
}

export default function Workspace({ role, section, name, theme, onToggleTheme, onLogout, organizationId,
  organizationControl, detailKey, platformPermissions = [], children }: {
  role: Role;
  section: string;
  name: string;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onLogout: () => void;
  organizationId?: number;
  organizationControl?: ReactNode;
  detailKey?: number;
  platformPermissions?: string[];
  children: ReactNode;
}) {
  const workspace = workspaces[role];
  const RoleMark = roleMarks[role];
  const sections: Record<string, string> = workspace.sections;
  const visibleSections = accessibleWorkspaceSections(role, platformPermissions);
  const [collapsed, setCollapsed] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const main = useRef<HTMLElement>(null);
  const account = useRef<HTMLDetailsElement>(null);
  const location = `${section}/${organizationId ?? ""}/${detailKey ?? ""}`;
  const lastSection = useRef(location);
  const closeNavigation = useCallback(() => drawer.current?.close(), []);

  useEffect(() => {
    document.title = `${sections[section] ?? "Book an appointment"} · Mediqo`;
    if (lastSection.current !== location) {
      lastSection.current = location;
      if (account.current) account.current.open = false;
      main.current?.focus({ preventScroll: true });
    }
  }, [section, sections, location]);

  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 48rem)");
    const closeDrawer = () => { if (desktop.matches) drawer.current?.close(); };
    desktop.addEventListener("change", closeDrawer);
    return () => desktop.removeEventListener("change", closeDrawer);
  }, []);

  const navigation = (close?: () => void) => {
    const renderLinks = (ids: readonly string[]) => ids.map(id => {
        if (!visibleSections.includes(id)) return null;
        const label = sections[id];
        const Icon = icons[id as keyof typeof icons];
        if (id === "notifications") return <NotificationNavigationLink key={id}
          href={workspacePath(role, id, organizationId)} active={id === section} close={close} />;
        return (
          <a key={id} href={workspacePath(role, id, organizationId)} title={label}
            aria-current={id === section ? "page" : undefined}
            onClick={event => followLink(event, close)}>
            <Icon size={19} aria-hidden="true" />
            <span>{label}</span>
          </a>
        );
    });
    const mainIds = roleNavigation[role].main;
    const moreIds = roleNavigation[role].more;
    return <nav className="workspace-links" aria-label={workspace.label}>
      <div className="workspace-link-group">{renderLinks(mainIds)}</div>
      {moreIds.some(id => visibleSections.includes(id)) && <details className="workspace-more-nav">
        <summary><Settings size={19} aria-hidden="true" /><span>More workspace tools</span><ChevronDown size={15} aria-hidden="true" /></summary>
        <div className="workspace-link-group">{renderLinks(moreIds)}</div>
      </details>}
    </nav>;
  };

  return (
    <div className={`workspace${collapsed ? " workspace-collapsed" : ""}`} data-theme={theme} data-role={role}>
      <a className="workspace-skip" href="#workspace-main">Skip to content</a>
      <aside className="workspace-sidebar">
        <WorkspaceBrand />
        {navigation()}
        <Button variant="ghost" className="workspace-collapse"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>
          <ChevronsLeft size={18} aria-hidden="true" /><span>Collapse sidebar</span>
        </Button>
      </aside>
      <div className="workspace-body">
        <header className="workspace-topbar">
          <Button variant="ghost" icon className="workspace-mobile-toggle" aria-label="Open navigation"
            aria-haspopup="dialog" onClick={() => drawer.current?.showModal()}>
            <Menu size={22} aria-hidden="true" />
          </Button>
          <div className="workspace-location"><span>{workspace.label}</span><strong>{sections[section] ?? "Book an appointment"}</strong></div>
          <a className="workspace-website-link" href="/" aria-label="Visit Mediqo website" onClick={event => followLink(event)}>
            <Globe2 size={17} aria-hidden="true" /><span>Explore Mediqo</span>
          </a>
          <NotificationNavigationLink className="workspace-topbar-notifications" href={workspacePath(role, "notifications", organizationId)}
            active={section === "notifications"} />
          <Button variant="ghost" icon className="workspace-theme-toggle" onClick={onToggleTheme}
            aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}>
            {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
          </Button>
          {organizationControl}
          <details className="workspace-account" ref={account}
            onKeyDown={event => {
              if (event.key === "Escape" && account.current?.open) {
                account.current.open = false;
                account.current.querySelector("summary")?.focus();
              }
            }}>
            <summary aria-label="Account options">
              <span className="workspace-avatar" aria-hidden="true">{name.trim().slice(0, 1).toUpperCase() || "M"}</span>
              <ChevronDown size={15} aria-hidden="true" />
            </summary>
            <div className="workspace-account-panel ds-card">
              <p>{name}</p>
              <a href={workspacePath(role, "overview", organizationId)} onClick={event => followLink(event)}>My Workspace</a>
              <a href="/" onClick={event => followLink(event)}>Explore Mediqo</a>
              <Button variant="destructive" onClick={onLogout}>Log out</Button>
            </div>
          </details>
        </header>
        <main className="workspace-main" id="workspace-main" tabIndex={-1} ref={main}>
          <span className="workspace-role-emblem" aria-hidden="true"><RoleMark /></span>{children}
        </main>
      </div>
      <dialog className="workspace-drawer" aria-label="Workspace navigation" ref={drawer}>
        <div className="workspace-drawer-head">
          <WorkspaceBrand />
          <Button variant="ghost" icon aria-label="Close navigation" onClick={() => drawer.current?.close()}>
            <X size={22} aria-hidden="true" />
          </Button>
        </div>
        {navigation(closeNavigation)}
      </dialog>
    </div>
  );
}
