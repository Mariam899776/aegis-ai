import {
  Play,
  Activity,
  Building2,
  FileSearch,
  FileStack,
  FileUp,
  FlaskConical,
  GitCompareArrows,
  History,
  KeyRound,
  LayoutDashboard,
  LogIn,
  MessagesSquare,
  Network,
  ScrollText,
  Search,
  Settings,
  ShieldAlert,
  Truck,
  UserPlus,
  Users,
  FolderKanban,
  type LucideIcon,
} from "lucide-react";

export interface AppRoute {
  path: string;
  label: string;
  icon: LucideIcon;
  group: "Overview" | "Documents" | "Intelligence" | "Governance" | "Administration";
  /** Milestone that delivers the page; null means it exists now. */
  milestone: number | null;
  description: string;
}

/**
 * The full navigation contract from the specification. Pages whose milestone has
 * not been reached yet render an explicit "not built yet" state rather than a
 * mock-up, so nothing on screen can be mistaken for working functionality.
 */
/**
 * The milestone this build reports. One constant, because a footer that names the
 * milestone by hand drifts behind the work - it did, twice.
 */
export const CURRENT_MILESTONE = { number: 10, name: "arabic and audit" } as const;

export const APP_ROUTES: AppRoute[] = [
  {
    path: "/",
    label: "Dashboard",
    icon: LayoutDashboard,
    group: "Overview",
    milestone: null,
    description: "Live system and deployment status.",
  },
  {
    path: "/documents",
    label: "Document Management",
    icon: FileStack,
    group: "Documents",
    milestone: null,
    description: "Browse, filter and manage the document corpus.",
  },
  {
    path: "/documents/upload",
    label: "Document Upload",
    icon: FileUp,
    group: "Documents",
    milestone: null,
    description: "Validated multi-format upload with duplicate detection.",
  },
  {
    path: "/processing",
    label: "Processing Monitor",
    icon: Activity,
    group: "Documents",
    milestone: null,
    description: "Live ingestion, parsing and embedding progress.",
  },
  {
    path: "/retrieval",
    label: "Retrieval",
    icon: Search,
    group: "Documents",
    milestone: null,
    description: "Index configuration and dense search over the chunk index.",
  },
  {
    path: "/chat",
    label: "AI Intelligence Chat",
    icon: MessagesSquare,
    group: "Intelligence",
    milestone: null,
    description: "Streaming answers with inline, expandable evidence.",
  },
  {
    path: "/evidence",
    label: "Evidence Viewer",
    icon: FileSearch,
    group: "Intelligence",
    milestone: null,
    description: "The exact passage behind every cited claim.",
  },
  {
    path: "/agent",
    label: "Agent Runs",
    icon: Play,
    group: "Intelligence",
    milestone: null,
    description: "Every reasoning run: nodes, timings, decisions, retries and approvals.",
  },
  {
    path: "/graph",
    label: "Knowledge Graph",
    icon: Network,
    group: "Intelligence",
    milestone: null,
    description: "Entities, relationships and multi-hop paths with provenance.",
  },
  {
    path: "/risks",
    label: "Risk Intelligence",
    icon: ShieldAlert,
    group: "Intelligence",
    milestone: null,
    description: "Evidence-backed risk register and scoring.",
  },
  {
    path: "/contradictions",
    label: "Contradiction Analysis",
    icon: GitCompareArrows,
    group: "Intelligence",
    milestone: 9,
    description: "Conflicting statements across documents, side by side.",
  },
  {
    path: "/projects",
    label: "Project Intelligence",
    icon: FolderKanban,
    group: "Intelligence",
    milestone: 9,
    description: "Per-project risk profile and document coverage.",
  },
  {
    path: "/suppliers",
    label: "Supplier Intelligence",
    icon: Truck,
    group: "Intelligence",
    milestone: null,
    description: "Supplier risk profile, contracts and incidents.",
  },
  {
    path: "/evaluation",
    label: "Evaluation Dashboard",
    icon: FlaskConical,
    group: "Governance",
    milestone: 11,
    description: "Measured retrieval and answer quality across strategies.",
  },
  {
    path: "/history",
    label: "Query History",
    icon: History,
    group: "Governance",
    milestone: 8,
    description: "Past questions, strategies and evidence trails.",
  },
  {
    path: "/audit",
    label: "Audit Logs",
    icon: ScrollText,
    group: "Governance",
    milestone: null,
    description: "Append-only record of security-relevant actions.",
  },
  {
    path: "/organization",
    label: "Organization",
    icon: Building2,
    group: "Administration",
    milestone: null,
    description: "Tenant profile and isolation boundary.",
  },
  {
    path: "/users",
    label: "User Management",
    icon: Users,
    group: "Administration",
    milestone: null,
    description: "Members, roles and account state.",
  },
  {
    path: "/roles",
    label: "Role Management",
    icon: KeyRound,
    group: "Administration",
    milestone: null,
    description: "Roles and the permissions attached to them.",
  },
  {
    path: "/settings",
    label: "Settings",
    icon: Settings,
    group: "Administration",
    milestone: 10,
    description: "Retrieval defaults, model configuration and security policy.",
  },
];

export const AUTH_ROUTES: AppRoute[] = [
  {
    path: "/login",
    label: "Sign in",
    icon: LogIn,
    group: "Overview",
    milestone: null,
    description: "JWT session with refresh rotation.",
  },
  {
    path: "/register",
    label: "Create account",
    icon: UserPlus,
    group: "Overview",
    milestone: null,
    description: "Organization bootstrap and first administrator.",
  },
];
