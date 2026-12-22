import { AlertTriangle, Database, Scale, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'

/** Static methodology, data coverage, adjustment accuracy, and survivorship-bias disclosure page. */
export default function About() {
  return (
    <div className="mx-auto grid w-full max-w-4xl gap-8 px-4 py-8">
      <header className="grid gap-2 border-b pb-5">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">About NSE Screener</h1>
        <p className="text-sm text-muted-foreground sm:text-base">
          An end-of-day stock scanner, adjusted charting viewer, and systematic backtester for NSE
          (India) equities — long-only, delivery, no F&amp;O.
        </p>
      </header>

      <section aria-labelledby="coverage-heading" className="grid gap-3">
        <div className="flex items-center gap-2">
          <Database className="size-5 text-primary" aria-hidden="true" />
          <h2 id="coverage-heading" className="text-xl font-semibold">
            NSE EOD Data Coverage
          </h2>
        </div>
        <ul className="grid list-disc gap-2 pl-5 text-sm text-muted-foreground">
          <li>
            Built strictly from official NSE daily Bhavcopy files starting{' '}
            <strong className="font-medium text-foreground">21 Nov 2016</strong>.
          </li>
          <li>
            Every calendar day is probed so weekend special trading sessions are included. The date
            inside every downloaded file must match the requested date.
          </li>
          <li>
            Regular equity series (<code className="text-foreground">EQ</code>,{' '}
            <code className="text-foreground">BE</code>, <code className="text-foreground">BZ</code>
            , <code className="text-foreground">SM</code>,{' '}
            <code className="text-foreground">ST</code>) are retained, including delisted symbols;
            ETFs and fund units (<code className="text-foreground">INF*</code> ISINs) are excluded.
          </li>
          <li>
            Renamed companies with the same ISIN issuer prefix are stitched into one continuous
            series when the indicator cache is built so moving averages and 52-week windows do not
            reset on a rename.
          </li>
        </ul>
      </section>

      <section aria-labelledby="adjustment-heading" className="grid gap-3">
        <div className="flex items-center gap-2">
          <Scale className="size-5 text-primary" aria-hidden="true" />
          <h2 id="adjustment-heading" className="text-xl font-semibold">
            Corporate-Action Adjustment Accuracy
          </h2>
        </div>
        <ul className="grid list-disc gap-2 pl-5 text-sm text-muted-foreground">
          <li>
            Raw NSE prices are never modified or deleted. Adjusted prices are computed on demand
            using backward cumulative adjustment factors from official corporate actions (both main
            board and SME) plus reviewed overrides.
          </li>
          <li>
            Splits, bonuses, consolidations, rights issues (using NSE’s published formula), and
            reviewed demergers are adjusted. Unexplained overnight gaps of 20% or more are flagged
            and queried against NSE by symbol — never guessed from price jumps.
          </li>
          <li>
            Regular cash dividends are intentionally kept unadjusted in price series and tracked
            separately inside the backtester. Known corporate-action discrepancies are recorded in
            the repository’s continuity report and data-health checks.
          </li>
        </ul>
      </section>

      <section
        aria-labelledby="bias-heading"
        className="grid gap-3 rounded-xl border border-amber-300 bg-amber-50/70 p-5 dark:border-amber-700/70 dark:bg-amber-950/40"
      >
        <div className="flex items-center gap-2">
          <AlertTriangle
            className="size-5 text-amber-700 dark:text-amber-400"
            aria-hidden="true"
          />
          <h2 id="bias-heading" className="text-xl font-semibold">
            Survivorship-Bias &amp; Backtest Disclosure
          </h2>
        </div>
        <p className="text-sm text-muted-foreground">
          Every backtest result carries an explicit{' '}
          <code className="font-medium text-foreground">survivorship_biased</code> flag because a
          per-date historical tradable universe snapshot is not stored yet. Treat historical
          performance accordingly:
        </p>
        <ul className="grid list-disc gap-1.5 pl-5 text-sm text-muted-foreground">
          <li>Signals fire at the close of day t and fill at the open of day t+1.</li>
          <li>If both stop and target touch within the same bar, the stop is assumed hit first.</li>
          <li>Overnight gaps through a stop exit at the open; Zerodha costs and slippage stay on.</li>
          <li>
            SME series (<code className="text-foreground">SM</code>,{' '}
            <code className="text-foreground">ST</code>) currently use the same default slippage
            model, which can be optimistic for thinly traded stocks.
          </li>
        </ul>
      </section>

      <section aria-labelledby="disclaimer-heading" className="grid gap-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="size-5 text-primary" aria-hidden="true" />
          <h2 id="disclaimer-heading" className="text-xl font-semibold">
            Disclaimer &amp; Privacy
          </h2>
        </div>
        <p className="text-sm text-muted-foreground">
          NSE Screener is a research and educational tool, not SEBI-registered investment advice.
          The public web interface reads prebuilt market Parquet files only and never writes to
          market tables.
        </p>
        <div className="flex flex-wrap gap-3 pt-2">
          <Button asChild>
            <Link to="/scan/new">Open Screener</Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/dashboard">View Dashboard</Link>
          </Button>
          <Button asChild variant="ghost">
            <Link to="/">Back to Home</Link>
          </Button>
        </div>
      </section>
    </div>
  )
}
