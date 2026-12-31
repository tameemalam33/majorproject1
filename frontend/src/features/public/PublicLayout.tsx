import { useEffect, useRef, type ComponentPropsWithoutRef, type ReactNode } from "react";
import { ArrowUpRight, Bell, ChevronDown, Home, LayoutDashboard, Menu, Moon, Newspaper, Search, Sun, UserRound, X } from "lucide-react";
import { Button, LoadingState } from "../../components/ui";
import { BrandLogo } from "../../components/BrandLogo";
import { followLink, useLocation } from "../../app/navigation";
import { workspacePath, type Role } from "../../app/routes";
import { useProtectedResource } from "../../lib/protectedResource";
import "./public.css";

type LinkProps = ComponentPropsWithoutRef<"a"> & { onNavigate?: () => void };

export function PublicLink({ onNavigate, onClick, ...props }: LinkProps) {
  return <a {...props} onClick={event => {
    onClick?.(event);
    followLink(event, onNavigate);
  }} />;
}

export function Brand() {
  return <PublicLink href="/" className="public-brand" aria-label="Mediqo home">
    <BrandLogo className="public-brand-mark" />Mediqo
  </PublicLink>;
}

const sections = [
  { href: "/", label: "Home" },
  { href: "/stories", label: "Community" },
  { href: "/#organizations", label: "For organizations" },
];

function PublicNotifications({ href, close }: { href: string; close?: () => void }) {
  const resource = useProtectedResource<{ unread_count: number }>("/notifications/?summary=true");
  const count = resource.data?.unread_count ?? 0;
  return <PublicLink href={href} className="public-notifications"
    aria-label={count ? `Notifications, ${count} unread` : "Notifications"} onNavigate={close}>
    <Bell size={18} aria-hidden="true" /><span>Notifications</span>
    {count > 0 && <span className="public-notification-count" aria-hidden="true">{count > 99 ? "99+" : count}</span>}
  </PublicLink>;
}

export function PublicLayout({ theme, role, profileName, workspaceHref, onLogout, onToggleTheme, children }: {
  theme: "light" | "dark";
  role?: Role;
  profileName?: string;
  workspaceHref?: string;
  onLogout?: () => void;
  onToggleTheme: () => void;
  children: ReactNode;
}) {
  const location = useLocation();
  const url = new URL(location, window.location.origin);
  const drawer = useRef<HTMLDialogElement>(null);
  const lastPage = useRef(url.pathname);
  const main = useRef<HTMLElement>(null);
  const closeDrawer = () => drawer.current?.close();
  function workspaceSectionPath(section: string) {
    if (!role) return "/sign-in";
    const remembered = new URL(workspaceHref ?? workspacePath(role), window.location.origin);
    const rawId = remembered.searchParams.get("organization");
    const organizationId = rawId && /^[1-9]\d*$/.test(rawId) ? Number(rawId) : undefined;
    return workspacePath(role, section, organizationId);
  }

  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 76rem)");
    const closeOnDesktop = () => { if (desktop.matches) drawer.current?.close(); };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);

  useEffect(() => {
    drawer.current?.close();
    if (lastPage.current !== url.pathname) {
      lastPage.current = url.pathname;
      main.current?.focus({ preventScroll: true });
    }
    if (/^#[a-z-]+$/.test(url.hash)) {
      const frame = requestAnimationFrame(() => document.getElementById(url.hash.slice(1))?.scrollIntoView());
      return () => cancelAnimationFrame(frame);
    }
  }, [url.pathname, url.hash]);

  function active(href: string) {
    if (href.includes("#")) return location === href;
    if (href === "/") return url.pathname === "/" && !url.hash;
    return url.pathname === href || url.pathname.startsWith(href + "/");
  }

  const links = (onNavigate?: () => void) => <nav aria-label="Public navigation" className="public-nav">
    <PublicLink href="/" aria-current={active("/") ? "page" : undefined} onNavigate={onNavigate}>Home</PublicLink>
    <details className="public-find-care">
      <summary>Find Care <ChevronDown size={15} aria-hidden="true" /></summary>
      <div><PublicLink href="/doctors" onNavigate={onNavigate}>Doctors</PublicLink>
        <PublicLink href="/hospitals" onNavigate={onNavigate}>Hospitals and clinics</PublicLink>
        <PublicLink href="/home-care" onNavigate={onNavigate}>Home Care</PublicLink></div>
    </details>
    {sections.slice(1).map(item => <PublicLink key={item.href} href={item.href}
      aria-current={active(item.href) ? (item.href.includes("#") ? "location" : "page") : undefined}
      onNavigate={onNavigate}>{item.label}</PublicLink>)}
  </nav>;
  const actions = (onNavigate?: () => void) => <div className="public-actions">
    {role ? <>
      <PublicNotifications href={workspaceSectionPath("notifications")} close={onNavigate} />
      <PublicLink href={workspaceHref ?? workspacePath(role)} onNavigate={onNavigate} className="ds-button primary">My Workspace</PublicLink>
      <details className="public-account">
        <summary aria-label="Profile and account actions">
          <span className="public-account-avatar" aria-hidden="true"><UserRound size={17} /></span>
          <span className="public-account-name">{profileName || "Account"}</span><ChevronDown size={15} aria-hidden="true" />
        </summary>
        <div className="public-account-panel ds-card">
          <p>{profileName || "Signed in to Mediqo"}</p>
          <PublicLink href={workspaceHref ?? workspacePath(role)} onNavigate={onNavigate}>My Workspace</PublicLink>
          <PublicLink href={workspaceSectionPath("settings")} onNavigate={onNavigate}>Profile and settings</PublicLink>
          {onLogout && <Button variant="destructive" onClick={() => { onNavigate?.(); onLogout(); }}>Log out</Button>}
        </div>
      </details>
    </> : <>
      <PublicLink href="/sign-in" onNavigate={onNavigate} className="ds-button ghost">Sign in</PublicLink>
      <PublicLink href="/sign-in?mode=signup" onNavigate={onNavigate} className="ds-button primary">Get started <ArrowUpRight size={16} aria-hidden="true" /></PublicLink>
    </>}
  </div>;

  return <div className="public-site" data-theme={theme}>
    <a href="#public-main" className="workspace-skip">Skip to content</a>
    <header className="public-header">
      <div className="public-container public-header-inner">
        <Brand />
        <div className="public-header-desktop">{links()}{actions()}</div>
        <Button type="button" icon variant="ghost" className="public-theme" onClick={onToggleTheme}
          aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}>
          {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
        </Button>
        <Button icon variant="outline" className="public-menu-toggle" aria-label="Open navigation" aria-haspopup="dialog"
          onClick={() => drawer.current?.showModal()}><Menu size={22} aria-hidden="true" /></Button>
      </div>
    </header>
    <main id="public-main" className="public-main" tabIndex={-1} ref={main}>{children}</main>
    <nav className="public-mobile-nav" aria-label="Quick navigation">
      <PublicLink href="/" aria-current={active("/") ? "page" : undefined}><Home size={18} aria-hidden="true" /><span>Home</span></PublicLink>
      <PublicLink href="/doctors"><Search size={18} aria-hidden="true" /><span>Find Care</span></PublicLink>
      <PublicLink href="/stories" aria-current={active("/stories") ? "page" : undefined}><Newspaper size={18} aria-hidden="true" /><span>Community</span></PublicLink>
      <PublicLink href={role ? workspaceHref ?? workspacePath(role) : "/sign-in"}><LayoutDashboard size={18} aria-hidden="true" /><span>Workspace</span></PublicLink>
    </nav>
    <footer className="public-footer">
      <div className="public-container public-footer-grid">
        <div><Brand /><p>Find healthcare professionals, book appointments, and manage your health documents.</p></div>
        <div><h2>Platform</h2>
          <PublicLink href="/doctors">Find doctors</PublicLink><PublicLink href="/hospitals">Find hospitals</PublicLink>
          <PublicLink href="/home-care">Home Care</PublicLink><PublicLink href="/#health-vault">Health Vault</PublicLink>
        </div>
        <div><h2>For organizations</h2>
          <PublicLink href="/organizations/apply">Apply to join</PublicLink>
          <PublicLink href="/#organizations">Organization tools</PublicLink>
        </div>
        <div><h2>Company</h2>
          <PublicLink href="/stories">Healthcare stories</PublicLink>
          <span className="public-footer-unavailable">Company information is not available yet.</span>
        </div>
        <div><h2>Resources and legal</h2>
          <PublicLink href="/#faq">Frequently asked questions</PublicLink>
          <span className="public-footer-unavailable">Support, privacy and terms pages are not available yet.</span>
        </div>
      </div>
      <div className="public-container public-footer-note"><small>© Mediqo</small><small>Healthcare discovery and connected care.</small></div>
    </footer>
    <dialog className="public-drawer" ref={drawer} aria-label="Public navigation menu">
      <div className="public-drawer-heading"><Brand />
        <Button variant="ghost" icon aria-label="Close navigation" onClick={closeDrawer}><X size={22} aria-hidden="true" /></Button>
      </div>
      {links(closeDrawer)}{actions(closeDrawer)}
    </dialog>
  </div>;
}

export function PublicLoading({ label }: { label: string }) {
  return <LoadingState label={label} />;
}

export function PublicStatus({ title, message, retry }: { title: string; message: string; retry?: () => void }) {
  return <div className="public-status ds-card">
    <h2>{title}</h2><p role={retry ? "alert" : undefined}>{message}</p>
    {retry && <Button variant="outline" onClick={retry}>Try again</Button>}
  </div>;
}
