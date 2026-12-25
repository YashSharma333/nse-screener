import {
  Bookmark,
  ChevronDown,
  Home,
  Info,
  LayoutDashboard,
  LineChart,
  LogIn,
  Menu,
  Plus,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Upload,
  UserCircle2,
} from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { apiPost } from '@/api/client'
import { useAuthMe } from '@/api/hooks'
import { ImportDialog } from '@/components/scans/ImportDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'
import { cn } from '@/lib/utils'
import { DataBadge } from './DataBadge'
import { SignInDialog } from './SignInDialog'
import { SymbolJumpForm } from './SymbolJumpForm'
import { ThemeSwitch } from './ThemeSwitch'

export interface HeaderUser {
  name: string
  email: string
  avatarUrl?: string | null
  role?: string
}

interface Props {
  /** Optional override (primarily for tests); otherwise loaded from `GET /api/auth/me`. */
  user?: HeaderUser | null
}

function navItemClass(active: boolean) {
  return cn(
    'inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap transition-colors',
    active
      ? 'bg-accent font-medium text-accent-foreground'
      : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
  )
}

function mobileLinkClass(active: boolean) {
  return cn(
    'flex items-center gap-2 rounded-md px-3 py-2 text-sm',
    active
      ? 'bg-accent font-medium text-accent-foreground'
      : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
  )
}

function BrandMark() {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect x="2" y="2" width="20" height="20" rx="5" className="fill-primary" />
      <path
        d="M6.5 15.5L10 12L13 14.5L17.5 8.5"
        className="stroke-primary-foreground"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="17.5" cy="8.5" r="1.5" className="fill-emerald-400" />
    </svg>
  )
}

/** Sticky top navigation bar with desktop dropdowns and a mobile sheet menu. */
export function Header({ user: userProp }: Props) {
  const { pathname } = useLocation()
  const queryClient = useQueryClient()
  const auth = useAuthMe()
  const user: HeaderUser | null =
    userProp !== undefined
      ? userProp
      : auth.data
        ? {
            name: auth.data.name,
            email: auth.data.email,
            avatarUrl: auth.data.avatar_url ?? null,
            role: auth.data.role,
          }
        : null
  const [importOpen, setImportOpen] = useState(false)
  const [signInOpen, setSignInOpen] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [chartsOpen, setChartsOpen] = useState(false)

  async function signOut() {
    try {
      await apiPost('/api/auth/logout', {})
    } finally {
      queryClient.setQueryData(['auth-me'], null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['my-scans'] }),
        queryClient.invalidateQueries({ queryKey: ['backtests'] }),
        queryClient.invalidateQueries({ queryKey: ['backtest-jobs'] }),
      ])
    }
  }

  const isScans = pathname === '/scan/new'
  const isScreener = pathname.startsWith('/scan/') && !isScans
  const isCharts = pathname.startsWith('/stock/') || pathname === '/watchlist'
  const isDashboard = pathname === '/dashboard'
  const isBacktests = pathname === '/backtests' || pathname.startsWith('/backtests/')
  const isPairs = pathname === '/pairs'
  const isAbout = pathname === '/about'
  const isAdmin = pathname === '/admin'
  const isOwner = user?.role === 'owner'

  return (
    <>
      <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur supports-backdrop-filter:bg-background/80">
        <div className="flex h-14 items-center gap-2 px-4">
          {/* Mobile menu trigger */}
          <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon-sm" className="lg:hidden" aria-label="Open menu">
                <Menu className="size-4" aria-hidden="true" />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-72 overflow-y-auto p-0">
              <SheetHeader className="border-b p-4 text-left">
                <SheetTitle className="flex items-center gap-2">
                  <BrandMark />
                  NSE Screener
                </SheetTitle>
                <SheetDescription>End-of-day scanner, charts and backtester.</SheetDescription>
              </SheetHeader>
              <nav aria-label="Mobile navigation" className="grid gap-4 p-4">
                <SymbolJumpForm
                  compact
                  placeholder="Symbol (e.g. TCS)"
                  buttonLabel="Go"
                  onNavigate={() => {
                    setMobileOpen(false)
                  }}
                />
                <div className="grid gap-1">
                  <Link
                    to="/"
                    aria-current={pathname === '/' ? 'page' : undefined}
                    className={mobileLinkClass(pathname === '/')}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <Home className="size-4" aria-hidden="true" />
                    Home
                  </Link>
                  <p className="mt-2 px-3 text-xs font-medium text-muted-foreground">Screener</p>
                  <Link
                    to="/scan/new"
                    aria-current={pathname === '/scan/new' ? 'page' : undefined}
                    className={mobileLinkClass(pathname === '/scan/new')}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <Plus className="size-4" aria-hidden="true" />
                    Scans
                  </Link>
                  <Link
                    to="/dashboard"
                    aria-current={isDashboard ? 'page' : undefined}
                    className={mobileLinkClass(isDashboard)}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <LayoutDashboard className="size-4" aria-hidden="true" />
                    Dashboard &amp; Scans
                  </Link>
                  <button
                    type="button"
                    className={cn(mobileLinkClass(false), 'w-full text-left')}
                    onClick={() => {
                      setMobileOpen(false)
                      setImportOpen(true)
                    }}
                  >
                    <Upload className="size-4" aria-hidden="true" />
                    Import JSON
                  </button>
                  <p className="mt-2 px-3 text-xs font-medium text-muted-foreground">Explore</p>
                  <Link
                    to="/watchlist"
                    aria-current={pathname === '/watchlist' ? 'page' : undefined}
                    className={mobileLinkClass(pathname === '/watchlist')}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <Bookmark className="size-4" aria-hidden="true" />
                    Watchlist
                  </Link>
                  <Link
                    to="/backtests"
                    aria-current={isBacktests ? 'page' : undefined}
                    className={mobileLinkClass(isBacktests)}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <TrendingUp className="size-4" aria-hidden="true" />
                    Backtester
                  </Link>
                  <Link
                    to="/pairs"
                    aria-current={isPairs ? 'page' : undefined}
                    className={mobileLinkClass(isPairs)}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <LineChart className="size-4" aria-hidden="true" />
                    Pairs
                  </Link>
                  <Link
                    to="/about"
                    aria-current={isAbout ? 'page' : undefined}
                    className={mobileLinkClass(isAbout)}
                    onClick={() => {
                      setMobileOpen(false)
                    }}
                  >
                    <Info className="size-4" aria-hidden="true" />
                    About
                  </Link>
                  {isOwner && (
                    <Link
                      to="/admin"
                      aria-current={isAdmin ? 'page' : undefined}
                      className={mobileLinkClass(isAdmin)}
                      onClick={() => {
                        setMobileOpen(false)
                      }}
                    >
                      <ShieldCheck className="size-4" aria-hidden="true" />
                      Admin
                    </Link>
                  )}
                </div>
                <div className="border-t pt-3">
                  {user === null ? (
                    <Button
                      variant="outline"
                      className="w-full justify-start gap-2"
                      onClick={() => {
                        setMobileOpen(false)
                        setSignInOpen(true)
                      }}
                    >
                      <LogIn className="size-4" aria-hidden="true" />
                      Sign in with Google
                    </Button>
                  ) : (
                    <div className="px-3 text-sm">
                      <p className="font-medium">{user.name}</p>
                      <p className="truncate text-xs text-muted-foreground">{user.email}</p>
                    </div>
                  )}
                </div>
              </nav>
            </SheetContent>
          </Sheet>

          {/* Brand logo */}
          <Link
            to="/"
            className="flex items-center gap-2 font-semibold whitespace-nowrap text-foreground"
          >
            <BrandMark />
            <span>NSE Screener</span>
          </Link>

          {/* Desktop navigation */}
          <nav aria-label="Main" className="ml-2 hidden items-center gap-1 lg:flex">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button type="button" className={navItemClass(isScreener)}>
                  Screener
                  <ChevronDown className="size-3.5 opacity-70" aria-hidden="true" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="w-48">
                <DropdownMenuItem asChild>
                  <Link to="/scan/new">
                    <Plus className="size-4" aria-hidden="true" />
                    New Scan
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/dashboard">
                    <Sparkles className="size-4" aria-hidden="true" />
                    Starter Scans
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={() => {
                    setImportOpen(true)
                  }}
                >
                  <Upload className="size-4" aria-hidden="true" />
                  Import JSON
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <DropdownMenu open={chartsOpen} onOpenChange={setChartsOpen}>
              <DropdownMenuTrigger asChild>
                <button type="button" className={navItemClass(isCharts)}>
                  Charts
                  <ChevronDown className="size-3.5 opacity-70" aria-hidden="true" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="w-72 p-2">
                <DropdownMenuLabel className="px-1 pt-0.5">Quick symbol jump</DropdownMenuLabel>
                <SymbolJumpForm
                  compact
                  placeholder="Symbol (e.g. TCS)"
                  buttonLabel="Go"
                  className="px-1 pb-2"
                  onNavigate={() => {
                    setChartsOpen(false)
                  }}
                />
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link to="/watchlist">
                    <Bookmark className="size-4" aria-hidden="true" />
                    Watchlist
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/stock/TCS">
                    <LineChart className="size-4" aria-hidden="true" />
                    Sample chart (TCS)
                  </Link>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            <Link
              to="/scan/new"
              aria-current={isScans ? 'page' : undefined}
              className={navItemClass(isScans)}
            >
              Scans
            </Link>
            <Link
              to="/dashboard"
              aria-current={isDashboard ? 'page' : undefined}
              className={navItemClass(isDashboard)}
            >
              Dashboard
            </Link>
            <Link
              to="/backtests"
              aria-current={isBacktests ? 'page' : undefined}
              className={navItemClass(isBacktests)}
            >
              Backtester
            </Link>
            <Link
              to="/pairs"
              aria-current={isPairs ? 'page' : undefined}
              className={navItemClass(isPairs)}
            >
              Pairs
            </Link>
            <Link
              to="/about"
              aria-current={isAbout ? 'page' : undefined}
              className={navItemClass(isAbout)}
            >
              About
            </Link>
            {isOwner && (
              <Link
                to="/admin"
                aria-current={isAdmin ? 'page' : undefined}
                className={navItemClass(isAdmin)}
              >
                Admin
              </Link>
            )}
          </nav>

          {/* Right utilities */}
          <div className="ml-auto flex items-center gap-2">
            <div className="hidden whitespace-nowrap md:block">
              <DataBadge />
            </div>
            <ThemeSwitch />
            {user === null ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSignInOpen(true)
                }}
              >
                <LogIn className="size-4" aria-hidden="true" />
                <span className="hidden sm:inline">Sign in</span>
              </Button>
            ) : (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Account menu for ${user.name}`}
                    className="gap-1.5"
                  >
                    {user.avatarUrl ? (
                      <img
                        src={user.avatarUrl}
                        alt=""
                        width={20}
                        height={20}
                        className="size-5 rounded-full object-cover"
                      />
                    ) : (
                      <UserCircle2 className="size-4" aria-hidden="true" />
                    )}
                    <span className="hidden max-w-28 truncate sm:inline">{user.name}</span>
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-52">
                  <DropdownMenuLabel className="grid gap-0.5">
                    <span className="font-medium text-foreground">{user.name}</span>
                    <span className="truncate font-normal">{user.email}</span>
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem asChild>
                    <Link to="/dashboard">Dashboard</Link>
                  </DropdownMenuItem>
                  <DropdownMenuItem asChild>
                    <Link to="/watchlist">Watchlist</Link>
                  </DropdownMenuItem>
                  <DropdownMenuItem asChild>
                    <Link to="/backtests">Backtester</Link>
                  </DropdownMenuItem>
                  {isOwner && (
                    <DropdownMenuItem asChild>
                      <Link to="/admin">Admin</Link>
                    </DropdownMenuItem>
                  )}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    onSelect={() => {
                      void signOut()
                    }}
                  >
                    Sign out
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
      </header>

      <ImportDialog open={importOpen} onOpenChange={setImportOpen} />
      <SignInDialog open={signInOpen} onOpenChange={setSignInOpen} />
    </>
  )
}
