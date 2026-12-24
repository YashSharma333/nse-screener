import {
  ArrowRight,
  BarChart3,
  CalendarDays,
  CandlestickChart,
  Filter,
  LogIn,
  Sparkles,
  TrendingUp,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuthMe } from '@/api/hooks'
import { SignInDialog } from '@/components/layout/SignInDialog'
import { SymbolJumpForm } from '@/components/layout/SymbolJumpForm'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

const STARTER_SCANS = [
  {
    id: 'golden_cross',
    name: 'Golden Cross',
    tag: 'Trend',
    summary: '50-day SMA crossing above the 200-day SMA on liquid EQ stocks.',
  },
  {
    id: 'rsi_oversold_bounce',
    name: 'RSI Oversold Bounce',
    tag: 'Mean Reversion',
    summary: 'RSI(14) recovering above 30 after an extended pullback.',
  },
  {
    id: 'near_52w_high',
    name: 'Near 52-Week High',
    tag: 'Momentum',
    summary: 'Close trading within reach of the prior 252-day adjusted high.',
  },
  {
    id: 'volume_surge',
    name: 'Volume Surge',
    tag: 'Activity',
    summary: 'Today’s volume exceeding 2× its prior 20-day average.',
  },
]

const FEATURES = [
  {
    title: 'Condition Builder',
    icon: Filter,
    description:
      'Compose visual condition trees with custom indicator periods, nested groups, series filters, and live server-side validation.',
  },
  {
    title: 'Adjusted Charts',
    icon: CandlestickChart,
    description:
      'Explore split, bonus, rights, and demerger-adjusted candlesticks with volume panes powered by Lightweight Charts.',
  },
  {
    title: 'History Grid',
    icon: CalendarDays,
    description:
      'Inspect a stock-by-day match matrix over the last 10, 20, or 60 sessions to see how consistently signals persist.',
  },
  {
    title: 'Backtester',
    icon: TrendingUp,
    description:
      'Evaluate strategies with next-open fills, stop-before-target priority, Zerodha costs and slippage, and survivorship disclosure.',
  },
]

/** Public landing page served at `/`. */
export default function Landing() {
  const [signInOpen, setSignInOpen] = useState(false)
  const auth = useAuthMe()
  const isSignedIn = auth.data != null

  return (
    <div className="mx-auto grid w-full max-w-6xl gap-12 px-4 py-8 md:py-12">
      {/* Hero section */}
      <section className="relative rounded-2xl border bg-card p-6 md:p-10">
        <div className="pointer-events-none absolute inset-0 overflow-hidden rounded-2xl">
          <img
            src="/images/hero-grid.svg"
            alt=""
            width={1200}
            height={420}
            aria-hidden="true"
            className="h-full w-full object-cover opacity-80"
          />
        </div>
        <div className="relative grid items-center gap-8 lg:grid-cols-12">
          <div className="grid gap-5 lg:col-span-6">
            <Badge variant="secondary" className="w-fit gap-1.5">
              <Sparkles className="size-3.5" aria-hidden="true" />
              Official NSE end-of-day data
            </Badge>
            <h1 className="text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
              Build, verify, and backtest NSE stock scans
            </h1>
            <p className="max-w-xl text-base text-muted-foreground">
              Screen Indian equities across daily Bhavcopy history since 2016 with
              corporate-action-adjusted prices, fast on-demand history grids, and transparent
              end-of-day backtesting.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Button asChild size="lg">
                <Link to="/scan/new">
                  Launch Screener
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              </Button>
              <Button asChild variant="outline" size="lg">
                <Link to="/dashboard">Browse Scans</Link>
              </Button>
              {!isSignedIn && (
                <Button
                  variant="ghost"
                  size="lg"
                  onClick={() => {
                    setSignInOpen(true)
                  }}
                >
                  <LogIn className="size-4" aria-hidden="true" />
                  Sign in with Google
                </Button>
              )}
            </div>
            <div className="max-w-md pt-1">
              <p className="mb-1.5 text-xs font-medium text-muted-foreground">
                Quick symbol chart lookup
              </p>
              <SymbolJumpForm />
            </div>
          </div>
          <div className="lg:col-span-6">
            <img
              src="/images/hero-preview.svg"
              alt="Illustration of the NSE Screener rule strip, adjusted candlestick chart with moving averages, and matching stock list"
              width={640}
              height={400}
              className="w-full rounded-xl border shadow-lg"
            />
          </div>
        </div>
      </section>

      {/* Starter scans */}
      <section aria-labelledby="starter-scans-heading" className="grid gap-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div className="grid gap-1">
            <h2 id="starter-scans-heading" className="text-2xl font-semibold tracking-tight">
              Starter scan ideas
            </h2>
            <p className="text-sm text-muted-foreground">
              Generic end-of-day patterns to customize inside the condition builder.
            </p>
          </div>
          <Button asChild variant="outline" size="sm">
            <Link to="/dashboard">
              Open Dashboard
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          </Button>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STARTER_SCANS.map((scan) => (
            <Link
              key={scan.id}
              to={`/scan/${scan.id}`}
              className="group grid gap-2 rounded-xl border bg-card p-4 text-card-foreground transition-colors hover:border-foreground/40 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <Badge variant="outline" className="w-fit">
                {scan.tag}
              </Badge>
              <h3 className="text-base font-semibold group-hover:underline">{scan.name}</h3>
              <p className="text-sm text-muted-foreground">{scan.summary}</p>
            </Link>
          ))}
        </div>
      </section>

      {/* Feature showcase */}
      <section aria-labelledby="features-heading" className="grid gap-4">
        <div className="grid gap-1">
          <h2 id="features-heading" className="text-2xl font-semibold tracking-tight">
            Built for transparent EOD research
          </h2>
          <p className="text-sm text-muted-foreground">
            One clean pipeline from official NSE files to charts, history grids, and backtests.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {FEATURES.map(({ title, icon: Icon, description }) => (
            <article
              key={title}
              className="grid gap-2 rounded-xl border bg-card p-5 text-card-foreground"
            >
              <div className="flex items-center gap-2.5">
                <span className="inline-flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
                  <Icon className="size-4" aria-hidden="true" />
                </span>
                <h3 className="text-base font-semibold">{title}</h3>
              </div>
              <p className="text-sm text-muted-foreground">{description}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Disclaimer footer */}
      <footer className="grid gap-3 border-t pt-6 text-xs text-muted-foreground sm:flex sm:items-center sm:justify-between">
        <div className="grid gap-1">
          <p className="flex items-center gap-1.5 font-medium text-foreground">
            <BarChart3 className="size-3.5" aria-hidden="true" />
            NSE Screener — Research &amp; educational use only
          </p>
          <p>
            Not investment advice. Data is end-of-day only (long-only delivery, no F&amp;O).
            Backtest results carry a survivorship-bias disclosure because no per-date tradable
            universe snapshot is stored yet.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-4">
          <Link to="/about" className="underline underline-offset-4 hover:text-foreground">
            Data &amp; methodology
          </Link>
          <Link to="/dashboard" className="underline underline-offset-4 hover:text-foreground">
            Dashboard
          </Link>
          <Link to="/backtests" className="underline underline-offset-4 hover:text-foreground">
            Backtester
          </Link>
        </div>
      </footer>

      <SignInDialog open={signInOpen} onOpenChange={setSignInOpen} />
    </div>
  )
}
