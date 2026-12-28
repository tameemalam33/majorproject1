import { lazy, Suspense } from "react";
import { LoadingState } from "../../components/ui";
import AdminOverview from "./AdminOverview";
import "./superadmin.css";

const Organizations = lazy(() => import("./Organizations"));
const Accounts = lazy(() => import("./Accounts"));
const ProfessionalVerification = lazy(() => import("./ProfessionalVerification"));
const StoryModeration = lazy(() => import("./StoryModeration"));
const Audit = lazy(() => import("./Audit"));
const PlatformControls = lazy(() => import("./PlatformControls"));
const PlatformCases = lazy(() => import("./PlatformCases"));
const PlatformHomeCareAnalytics = lazy(() => import("./PlatformHomeCareAnalytics"));
const PlatformAccessGrants = lazy(() => import("./PlatformAccessGrants"));

export interface SuperAdminProps {
  name: string;
  email: string;
  accountId: number;
  section: string;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onLogout: () => void;
}

export default function SuperAdminDashboard(props: SuperAdminProps) {
  const { section } = props;
  let content;
  switch (section) {
    case "organizations": content = <Organizations />; break;
    case "users": content = <Accounts accountId={props.accountId} />; break;
    case "verification": content = <ProfessionalVerification />; break;
    case "stories": content = <StoryModeration />; break;
    case "audit": content = <Audit />; break;
    case "cases": content = <PlatformCases accountId={props.accountId} />; break;
    case "home-care": content = <PlatformHomeCareAnalytics />; break;
    case "analytics": content = <AdminOverview title="Platform analytics" />; break;
    case "health": content = <PlatformControls />; break;
    case "platform-access": content = <PlatformAccessGrants />; break;
    case "settings": content = <PlatformControls />; break;
    case "announcements": content = <PlatformControls />; break;
    default: content = <AdminOverview />;
  }

  return <div className="superadmin">
    <Suspense fallback={<LoadingState label="Loading this section…" />}>{content}</Suspense>
  </div>;
}
