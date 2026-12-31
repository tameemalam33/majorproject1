import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { Doctor } from "../LandingPage";
import { Button, LoadingState, StatusPanel } from "../components/ui";
import { API_URL } from "../lib/api";
import { navigate, useRoute } from "./navigation";
import { accessibleWorkspaceSections, hasOrganizationContext, resolveWorkspaceReturnPath, workspacePath } from "./routes";
import { useAccount } from "./useAccount";
import { PublicLayout, PublicLoading } from "../features/public/PublicLayout";
import "../App.css";

const AuthPage = lazy(() => import("../features/auth/AuthPage"));
const LandingPage = lazy(() => import("../LandingPage"));
const StaffInvitation = lazy(() => import("../features/auth/StaffInvitation"));
const Directory = lazy(() => import("../features/public/Directory"));
const PublicProfile = lazy(() => import("../features/public/PublicProfile"));
const OrganizationApplication = lazy(() => import("../features/public/OrganizationApplication"));
const OrganizationClarification = lazy(() => import("../features/public/OrganizationClarification"));
const BookingPage = lazy(() => import("../features/appointments/BookingPage"));
const PatientDashboard = lazy(() => import("../features/patient/PatientDashboard"));
const DoctorDashboard = lazy(() => import("../features/doctors/DoctorDashboard"));
const NurseDashboard = lazy(() => import("../features/nurse/NurseDashboard"));
const ReceptionDashboard = lazy(() => import("../features/reception/ReceptionDashboard"));
const OrganizationDashboard = lazy(() => import("../features/organization/OrganizationDashboard"));
const SuperAdminDashboard = lazy(() => import("../features/superadmin/SuperAdminDashboard"));
const Notifications = lazy(() => import("../features/clinical/Notifications"));
const HomeCareCatalogue = lazy(() => import("../features/homecare/HomeCareCatalogue"));
const HomeCareConfig = lazy(() => import("../features/homecare/HomeCareConfig"));
const HomeCareWorkspace = lazy(() => import("../features/homecare/HomeCareWorkspace"));
const HomeCareAnalytics = lazy(() => import("../features/homecare/HomeCareAnalytics"));
const loadWorkspace = () => import("./Workspace");
const Workspace = lazy(loadWorkspace);

type Theme = "light" | "dark";

function BookingRoute({ doctorId, initialDoctor }: {
  doctorId: number;
  initialDoctor?: Doctor;
}) {
  const [doctor, setDoctor] = useState(initialDoctor);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (initialDoctor) return;
    const controller = new AbortController();
    async function loadDoctor() {
      try {
        const response = await fetch(API_URL + "/public/doctors/" + doctorId + "/", { signal: controller.signal });
        if (!response.ok) throw new Error("This doctor is unavailable for booking.");
        const record = await response.json();
        if (!controller.signal.aborted) setDoctor(record);
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Could not load the doctor.");
      }
    }
    void loadDoctor();
    return () => controller.abort();
  }, [doctorId, attempt, initialDoctor]);

  if (error) return <StatusPanel title="Booking unavailable" error actions={
    <Button variant="outline" onClick={() => { setError(""); setAttempt(previous => previous + 1); }}>Try again</Button>
  }>{error}</StatusPanel>;
  if (!doctor) return <LoadingState label="Loading appointment booking…" />;
  return <BookingPage doctor={doctor}
    onBack={() => navigate(workspacePath("PATIENT", "doctors"))}
    onBookingSuccess={() => navigate(workspacePath("PATIENT", "appointments"), true)} />;
}

function NetworkStatus() {
  const [online, setOnline] = useState(() => navigator.onLine);
  const [restored, setRestored] = useState(false);
  useEffect(() => {
    let timer = 0;
    const offline = () => { window.clearTimeout(timer); setOnline(false); setRestored(false); };
    const onlineAgain = () => {
      setOnline(true); setRestored(true); timer = window.setTimeout(() => setRestored(false), 5000);
    };
    window.addEventListener("offline", offline);
    window.addEventListener("online", onlineAgain);
    return () => { window.clearTimeout(timer); window.removeEventListener("offline", offline); window.removeEventListener("online", onlineAgain); };
  }, []);
  if (online && !restored) return null;
  return <div className={online ? "network-status restored" : "network-status offline"} role="status" aria-live="polite">
    {online ? "Connection restored. Retry any action that did not finish." : "You are offline. Changes are not being sent; reconnect and retry."}
  </div>;
}

export default function App() {
  const route = useRoute();
  const account = useAccount(route.page !== "staff-invitation");
  const signOutForExpiry = useRef(account.signOut);
  useEffect(() => { signOutForExpiry.current = account.signOut; }, [account.signOut]);
  const [selectedDoctor, setSelectedDoctor] = useState<Doctor>();
  const [passwordUpdated, setPasswordUpdated] = useState(false);
  const [theme, setTheme] = useState<Theme>(() => {
    try { return localStorage.getItem("mediqo-theme") === "dark" ? "dark" : "light"; }
    catch { return "light"; }
  });

  const profile = account.profile;
  const profileRole = profile?.role;
  const profileOrganizations = profile?.organizations;
  const isWorkspaceRoute = route.page === "workspace";
  const workspaceRouteRole = isWorkspaceRoute ? route.role : undefined;
  const workspaceRouteOrganizationId = isWorkspaceRoute ? route.organizationId : undefined;
  const authMode = new URLSearchParams(window.location.search).get("mode");
  const sessionExpired = new URLSearchParams(window.location.search).get("reason") === "session-expired";
  const shouldOpenWorkspace = profile && route.page === "sign-in" && authMode !== "reset" && !account.recoveryRequired;
  const defaultPath = profile ? workspacePath(profile.role) : "/";
  const workspaceReturnKey = account.subject ? `mediqo-last-workspace:${account.subject}` : "";
  let storedWorkspace: string | null = null;
  if (profile && workspaceReturnKey) {
    try { storedWorkspace = sessionStorage.getItem(workspaceReturnKey); }
    catch { /* The role default remains available when session storage is unavailable. */ }
  }
  const authorizedOrganizationIds = profile?.organizations?.filter(org => org.is_active && org.role === profile.role)
    .map(org => org.id) ?? [];
  const allowedWorkspaceSections = profile
    ? accessibleWorkspaceSections(profile.role, profile.platform_permissions ?? []) : [];
  const workspaceHref = profile
    ? resolveWorkspaceReturnPath(profile.role, storedWorkspace, authorizedOrganizationIds, allowedWorkspaceSections)
    : defaultPath;
  const publicDirectoryTitle = route.page === "directory" ? {
    doctors: "Find doctors", hospitals: "Hospitals and clinics", stories: "Healthcare stories",
  }[route.kind] : null;

  useEffect(() => {
    if (route.page === "workspace" || route.page === "book") void loadWorkspace().catch(() => {});
  }, [route.page]);

  useEffect(() => {
    const expired = () => {
      void signOutForExpiry.current().then(ok => {
        if (ok) navigate("/sign-in?reason=session-expired", true, true);
      });
    };
    window.addEventListener("mediqo:session-expired", expired);
    return () => window.removeEventListener("mediqo:session-expired", expired);
  }, []);

  useEffect(() => {
    if (account.recovering) {
      document.title = "Reset your password · Mediqo";
      navigate("/sign-in?mode=reset", true);
    } else if (shouldOpenWorkspace) navigate(defaultPath, true);
    else if (route.page === "home") document.title = "Mediqo · Find healthcare";
    else if (route.page === "sign-in") document.title = "Sign in · Mediqo";
    else if (route.page === "home-care") document.title = "Home Care · Mediqo";
    else if (publicDirectoryTitle) document.title = publicDirectoryTitle + " · Mediqo";
    else if (route.page === "organization-apply") document.title = "Organization application · Mediqo";
  }, [shouldOpenWorkspace, defaultPath, account.recovering, route.page, publicDirectoryTitle]);

  useEffect(() => {
    if (!profileRole || !workspaceReturnKey || !isWorkspaceRoute || workspaceRouteRole !== profileRole) return;
    if (workspaceRouteOrganizationId !== null && workspaceRouteOrganizationId !== undefined && !(profileOrganizations ?? []).some(org =>
      org.id === workspaceRouteOrganizationId && org.is_active && org.role === profileRole)) return;
    try { sessionStorage.setItem(workspaceReturnKey, window.location.pathname + window.location.search); }
    catch { /* Workspace navigation remains usable without this convenience. */ }
  }, [account.subject, profileRole, profileOrganizations, isWorkspaceRoute, workspaceRouteRole,
    workspaceRouteOrganizationId, workspaceReturnKey]);

  function toggleTheme() {
    const next = theme === "light" ? "dark" : "light";
    setTheme(next);
    try { localStorage.setItem("mediqo-theme", next); } catch { /* Preference remains in memory. */ }
  }

  async function handleLogout() {
    setSelectedDoctor(undefined);
    setPasswordUpdated(false);
    if (await account.signOut()) {
      if (workspaceReturnKey) {
        try { sessionStorage.removeItem(workspaceReturnKey); } catch { /* Sign-out remains complete. */ }
      }
      navigate("/", true);
    }
  }

  function bookDoctor(doctor: Doctor | number) {
    setSelectedDoctor(typeof doctor === "number" ? undefined : doctor);
    navigate("/book/" + (typeof doctor === "number" ? doctor : doctor.id));
  }

  const gate = (content: React.ReactNode) => <main className="workspace-gate" data-theme={theme}><NetworkStatus />{content}</main>;
  const auth = () => (
    <Suspense fallback={gate(<LoadingState label="Loading sign-in…" />)}>
      <><NetworkStatus />{sessionExpired && <div className="network-status restored" role="status">Your session expired. Sign in again to continue.</div>}
      <AuthPage theme={theme} recovering={account.recovering} recoveryRequired={account.recoveryRequired}
        passwordUpdated={passwordUpdated} onCancelRecovery={() => {
          void account.signOut().then(ok => { if (ok) navigate("/sign-in?mode=recover", true); });
        }} onPasswordUpdated={async () => {
        if (await account.signOut()) {
          setPasswordUpdated(true);
          navigate("/sign-in", true);
        }
      }} /></>
    </Suspense>
  );
  if (account.logout === "pending") return gate(<LoadingState label="Signing out securely…" />);
  if (account.logout === "failed") return gate(<StatusPanel title="Sign-out could not be confirmed" error actions={
    <Button onClick={() => void handleLogout()}>Retry sign-out</Button>
  }>Reconnect and retry to end your Supabase session.</StatusPanel>);

  if (account.recoveryRequired) return auth();
  if (route.page === "staff-invitation") return gate(<Suspense fallback={<LoadingState label="Opening staff invitation…" />}>
    <StaffInvitation />
  </Suspense>);

  if (route.page === "home" || route.page === "home-care" || route.page === "directory" || route.page === "public-profile" || route.page === "organization-apply" || route.page === "organization-clarification") {
    return <PublicLayout theme={theme} role={profile?.role} profileName={profile?.full_name || profile?.email}
      workspaceHref={profile ? workspaceHref : undefined} onLogout={profile ? () => void handleLogout() : undefined}
      onToggleTheme={toggleTheme}>
      <NetworkStatus />
      <Suspense fallback={<div className="public-container public-section"><PublicLoading label="Loading page…" /></div>}>
        {route.page === "home" ? <LandingPage role={profile?.role} onBookDoctor={bookDoctor} />
          : route.page === "home-care" ? <HomeCareCatalogue onRequest={serviceId => navigate(workspacePath("PATIENT", "home-care") + "?service=" + serviceId)} />
          : route.page === "directory" ? <Directory key={route.kind} kind={route.kind} onBookDoctor={bookDoctor} />
          : route.page === "public-profile" ? <PublicProfile key={route.kind + route.id} kind={route.kind} id={route.id} onBookDoctor={bookDoctor} />
          : route.page === "organization-clarification" ? <OrganizationClarification applicationId={route.applicationId} />
          : <OrganizationApplication />}
      </Suspense>
    </PublicLayout>;
  }

  if (account.signedIn && account.error) return gate(<StatusPanel title="Unable to verify your account" error actions={<>
    <Button onClick={account.retry}>Try again</Button>
    <Button variant="outline" onClick={() => void handleLogout()}>Log out</Button>
  </>}>{account.error}</StatusPanel>);

  if (route.page === "missing") return gate(<StatusPanel title="Page unavailable" actions={
    <Button onClick={() => navigate(defaultPath)}>Continue to Mediqo</Button>
  }>This address does not match an available page.</StatusPanel>);

  if (account.loading || shouldOpenWorkspace) return gate(<LoadingState label="Verifying your account…" />);

  if (!profile || route.page === "sign-in" && authMode === "reset") return auth();

  const role = profile.role;
  if ((route.page === "workspace" && route.role !== role) || (route.page === "book" && role !== "PATIENT")) {
    return gate(<StatusPanel title="Access unavailable" actions={
      <Button onClick={() => navigate(defaultPath, true)}>Open my workspace</Button>
    }>Your account does not have access to this workspace.</StatusPanel>);
  }

  const section = route.page === "workspace" ? route.section : route.page === "book" ? "booking" : "overview";
  const organizations = hasOrganizationContext(role) ? (profile.organizations ?? []).filter(org =>
    org.is_active && org.role === role &&
    (role === "ORGANIZATION_ADMIN" || org.verification_status === "APPROVED")) : [];
  const requestedId = route.page === "workspace" ? route.organizationId : null;
  const organization = requestedId === null
    ? (organizations.find(org => org.verification_status === "APPROVED") ?? organizations[0])
    : organizations.find(org => org.id === requestedId);
  const organizationControl = organizations.length > 1 ? (
    <select className="ds-control workspace-org" aria-label="Select organization" value={organization?.id ?? ""}
      onChange={event => navigate(workspacePath(role, section, Number(event.target.value)))}>
      {!organization && <option value="" disabled>Select organization</option>}
      {organizations.map(org => <option key={org.id} value={org.id}>{org.name}</option>)}
    </select>
  ) : organization && <span className="workspace-organization-name">{organization.name}</span>;

  const name = profile.full_name || profile.email;
  const common = { theme, onToggleTheme: toggleTheme, onLogout: () => void handleLogout() };

  let content;
  if (route.page === "book") {
    content = <BookingRoute key={route.doctorId + window.location.search} doctorId={route.doctorId}
      initialDoctor={selectedDoctor?.id === route.doctorId ? selectedDoctor : undefined} />;
  } else if (section === "home-care" || section === "home-care-configuration" || section === "home-care-analytics") {
    content = role === "SUPER_ADMIN" ? <HomeCareAnalytics />
      : role !== "PATIENT" && organization?.verification_status !== "APPROVED"
        ? <StatusPanel title="Home Care access unavailable">Select an approved organization.</StatusPanel>
        : section === "home-care-configuration" && organization ? <HomeCareConfig key={organization.id} organization={organization} />
        : section === "home-care-analytics" && organization ? <HomeCareAnalytics key={organization.id} organizationId={organization.id} />
        : <HomeCareWorkspace key={organization?.id ?? role} role={role} organization={organization} />;
  } else if (section === "notifications") {
    content = <Notifications role={role} organizationId={organization?.id} />;
  } else if (role === "ORGANIZATION_ADMIN") {
    content = <OrganizationDashboard key={organization?.id ?? requestedId ?? "none"} {...common} name={name}
      email={profile.email} organization={organization} organizations={organizations} requestedId={requestedId} section={section} />;
  } else if (role === "PATIENT") {
    content = <PatientDashboard {...common} patientName={name} email={profile.email} section={section}
      profileId={route.page === "workspace" ? route.profileId : undefined} onNameChange={account.updateName}
      onBookDoctor={bookDoctor} />;
  } else if (role === "DOCTOR") {
    content = <DoctorDashboard key={organization?.id ?? requestedId ?? "none"} {...common} name={name} email={profile.email}
      organization={organization} organizations={organizations} requestedId={requestedId} section={section} onNameChange={account.updateName} />;
  } else if (role === "NURSE") {
    content = <NurseDashboard key={organization?.id ?? requestedId ?? "none"} {...common} name={name} email={profile.email}
      organization={organization} organizations={organizations} requestedId={requestedId} section={section} />;
  } else if (role === "RECEPTIONIST") {
    content = <ReceptionDashboard key={organization?.id ?? requestedId ?? "none"} {...common}
      organization={organization} section={section} email={profile.email} />;
  } else {
    content = <SuperAdminDashboard {...common} section={section} name={name} email={profile.email} accountId={profile.id} />;
  }

  return <><NetworkStatus /><Suspense fallback={gate(<LoadingState />)}>
    <Workspace key={account.subject + ":" + role} {...common} role={role} section={section} name={name}
      platformPermissions={profile.platform_permissions} organizationId={organization?.id} organizationControl={organizationControl}
      detailKey={route.page === "workspace" ? route.profileId : route.page === "book" ? route.doctorId : undefined}>
      <Suspense fallback={<LoadingState />}>{content}</Suspense>
    </Workspace>
  </Suspense></>;
}
