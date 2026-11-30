import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState } from "react";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  ChevronsUpDownIcon,
  LayoutDashboardIcon,
  LifeBuoyIcon,
  LogOutIcon,
  FolderOpenIcon,
  GitCompareIcon,
  UserIcon,
} from "lucide-react";
import type { UserDto } from "@cdip/shared";
import { api } from "@/api";
import { LogoMark } from "@/components/Logo";
import { ModeToggle } from "@/components/theme-provider";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { cn } from "@/lib/utils";
import { useAppStore, type View } from "@/store";

// Drawing Compare is its own app (deploy/docker-compose.compare.yml), on port 8100 of this machine.
const COMPARE_URL =
  import.meta.env.VITE_COMPARE_URL || `${window.location.protocol}//${window.location.hostname}:8100`;

/**
 * Signed-in chrome: shadcn's inset sidebar (brand, grouped nav, user menu) and
 * a sticky page header. Navigation is store state, not a router — `view` plus
 * selectedProjectId is the whole location — so the nav items set `view`
 * directly and mark themselves active off it.
 */
/**
 * Open Drawing Compare signed in as this user: the tab opens at once (so no popup
 * blocker steps in) and is sent on with a one-time ticket. Without one it opens
 * plain, and Drawing Compare says to come back through this link.
 */
function openCompare(event: React.MouseEvent) {
  event.preventDefault();
  const tab = window.open("", "_blank");
  if (!tab) return void window.open(COMPARE_URL, "_blank", "noopener");
  tab.opener = null;
  api
    .compareTicket()
    .then(({ ticket }) => (tab.location.href = `${COMPARE_URL}/sso?ticket=${ticket}`))
    .catch(() => (tab.location.href = COMPARE_URL));
}

const NAV: { group: string; items: { view: View; label: string; icon: React.ElementType }[] }[] = [
  {
    group: "Workspace",
    items: [
      { view: "dashboard", label: "Dashboard", icon: LayoutDashboardIcon },
      { view: "projects", label: "Projects", icon: FolderOpenIcon },
    ],
  },
  {
    group: "Account",
    items: [
      { view: "account", label: "Account", icon: UserIcon },
      { view: "support", label: "Support", icon: LifeBuoyIcon },
    ],
  },
];

/**
 * Where a page puts its own header content: the element right of the
 * breadcrumb. The project view portals its status, facts and quick actions
 * into it, so they sit in the one bar that is always on screen instead of a
 * card that pushed the workspace down. Null until the header has mounted.
 */
const HeaderSlotContext = createContext<HTMLElement | null>(null);

export function useHeaderSlot(): HTMLElement | null {
  return useContext(HeaderSlotContext);
}

const TITLES: Record<View, string> = {
  dashboard: "Dashboard",
  projects: "Projects",
  account: "Account",
  support: "Support",
};

export function AppShell({
  user,
  onSignOut,
  children,
}: {
  user: UserDto;
  onSignOut: () => void;
  children: React.ReactNode;
}) {
  const view = useAppStore((s) => s.view);
  const [headerSlot, setHeaderSlot] = useState<HTMLElement | null>(null);
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const openProject = useAppStore((s) => s.openProject);

  // Same query key ProjectView uses, so the open project's name comes from the
  // cache rather than a second request.
  const project = useQuery({
    queryKey: ["projects", selectedProjectId],
    queryFn: async () => (await api.listProjects()).find((p) => p.id === selectedProjectId),
    enabled: Boolean(selectedProjectId),
  });

  return (
    <SidebarProvider className="h-svh min-h-0 overflow-hidden">
      <AppSidebar user={user} onSignOut={onSignOut} />
      <SidebarInset className="min-h-0">
        <header className="bg-background/80 sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b px-4 backdrop-blur">
          <SidebarTrigger className="-ml-1" />
          <Separator orientation="vertical" className="mr-1 h-4" />
          {selectedProjectId ? (
            <>
              {/* Breadcrumb doubles as the way back out of the project. */}
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => openProject(null)}
                aria-label="Back to projects"
              >
                <ChevronLeftIcon />
              </Button>
              <button
                className="text-muted-foreground hover:text-foreground text-sm transition-colors"
                onClick={() => openProject(null)}
              >
                Projects
              </button>
              <ChevronRightIcon className="text-muted-foreground/60 size-4 shrink-0" />
              <span className="max-w-[40vw] shrink-0 truncate text-sm font-medium">
                {project.data?.name ?? "…"}
              </span>
            </>
          ) : (
            <span className="text-sm font-medium">{TITLES[view]}</span>
          )}
          <div ref={setHeaderSlot} className="flex min-w-0 flex-1 items-center gap-3" />
          <div className="flex shrink-0 items-center gap-1">
            <ModeToggle />
            <UserMenu user={user} onSignOut={onSignOut} align="end" compact />
          </div>
        </header>
        {/* Pages own their scrolling so the project view can fill the height. */}
        <HeaderSlotContext.Provider value={headerSlot}>
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden">{children}</div>
        </HeaderSlotContext.Provider>
      </SidebarInset>
    </SidebarProvider>
  );
}

function AppSidebar({ user, onSignOut }: { user: UserDto; onSignOut: () => void }) {
  const view = useAppStore((s) => s.view);
  const setView = useAppStore((s) => s.setView);
  const { isMobile, setOpenMobile } = useSidebar();

  const go = (next: View) => {
    setView(next);
    if (isMobile) setOpenMobile(false);
  };

  return (
    <Sidebar variant="inset" collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              size="lg"
              onClick={() => go("dashboard")}
            >
              {/* Wrapped: the menu-button variant forces direct-child svgs to 16px. */}
              <div className="flex shrink-0 items-center">
                <LogoMark className="size-8" />
              </div>
              <div className="grid flex-1 text-left leading-tight">
                <span className="truncate font-semibold">ArcAligned.AI</span>
                <span className="text-muted-foreground truncate text-xs">Drawing intelligence</span>
              </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        {NAV.map((group) => (
          <SidebarGroup key={group.group}>
            <SidebarGroupLabel>{group.group}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {group.items.map((item) => (
                  <SidebarMenuItem key={item.view}>
                    <SidebarMenuButton
                      isActive={view === item.view}
                      tooltip={item.label}
                      onClick={() => go(item.view)}
                    >
                      <item.icon />
                      <span>{item.label}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
                {group.group === "Workspace" && (
                  <SidebarMenuItem>
                    <SidebarMenuButton asChild tooltip="Drawing Compare">
                      <a href={COMPARE_URL} target="_blank" rel="noopener noreferrer" onClick={openCompare}>
                        <GitCompareIcon />
                        <span>Drawing Compare</span>
                      </a>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                )}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <UserMenu user={user} onSignOut={onSignOut} align="start" side="right" />
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}

/**
 * The account menu. Rendered twice — as the sidebar footer card and as the
 * header avatar (`compact`) — because the sidebar can be collapsed away.
 */
function UserMenu({
  user,
  onSignOut,
  align,
  side,
  compact = false,
}: {
  user: UserDto;
  onSignOut: () => void;
  align: "start" | "end";
  side?: "right" | "bottom";
  compact?: boolean;
}) {
  const setView = useAppStore((s) => s.setView);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {compact ? (
          <button className="focus-visible:ring-ring/50 rounded-full outline-none focus-visible:ring-[3px]">
            <InitialsAvatar name={user.name} className="size-8" />
            <span className="sr-only">Open account menu</span>
          </button>
        ) : (
          <SidebarMenuButton
            size="lg"
            className="data-[state=open]:bg-sidebar-accent data-[state=open]:text-sidebar-accent-foreground"
          >
            <InitialsAvatar name={user.name} />
            <div className="grid flex-1 text-left text-sm leading-tight">
              <span className="truncate font-medium">{user.name}</span>
              <span className="text-muted-foreground truncate text-xs">{user.email}</span>
            </div>
            <ChevronsUpDownIcon className="ml-auto size-4" />
          </SidebarMenuButton>
        )}
      </DropdownMenuTrigger>
      <DropdownMenuContent
        className="w-56 rounded-lg"
        align={align}
        side={side}
        sideOffset={4}
      >
        <DropdownMenuLabel className="p-0 font-normal">
          <div className="flex items-center gap-2 px-1 py-1.5 text-left text-sm">
            <InitialsAvatar name={user.name} />
            <div className="grid flex-1 leading-tight">
              <span className="truncate font-medium">{user.name}</span>
              <span className="text-muted-foreground truncate text-xs">{user.email}</span>
            </div>
          </div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem onClick={() => setView("account")}>
            <UserIcon />
            Account settings
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => setView("support")}>
            <LifeBuoyIcon />
            Support
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onClick={onSignOut}>
          <LogOutIcon />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Initials avatar — the app has no uploaded profile images. */
export function InitialsAvatar({ name, className }: { name: string; className?: string }) {
  const initials =
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase())
      .join("") || "?";
  return (
    <Avatar className={cn("size-8 rounded-lg", className)}>
      <AvatarFallback className="bg-primary text-primary-foreground rounded-lg font-medium">
        {initials}
      </AvatarFallback>
    </Avatar>
  );
}
