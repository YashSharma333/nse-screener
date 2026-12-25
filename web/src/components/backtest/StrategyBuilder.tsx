import { useMemo, useState } from 'react'
import { apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import { useCatalog, useMyScans, useScans } from '@/api/hooks'
import type { BacktestJobResponse } from '@/api/types'
import { GroupView } from '@/components/rules/GroupView'
import { OperationMenu } from '@/components/rules/ExpressionEditor'
import { OperandPicker } from '@/components/rules/OperandPicker'
import { OperandBody } from '@/components/rules/RuleLine'
import { Button } from '@/components/ui/button'
import { describeOperand } from '@/model/catalog'
import { parseTree, type MathOp, type Node } from '@/model/tree'

export type StopMode = 'structure_low' | 'atr' | 'percentage' | 'expression'
type TargetMode = 'none' | 'rr_multiple' | 'percentage'
type TrailMode = 'none' | 'atr' | 'percentage' | 'custom_rule'

const EMPTY_GROUP: Node = { type: 'group', mode: 'all', children: [] }

function buildStructureStop(lookback: number, bufferPct: number): Node {
  const base: Node =
    lookback <= 1
      ? { type: 'field', name: 'low' }
      : {
          type: 'window',
          stat: 'min',
          length: Math.max(1, Math.round(lookback)),
          source: { type: 'field', name: 'low' },
        }
  if (!Number.isFinite(bufferPct) || bufferPct <= 0) return base
  const factor = Number((1 - bufferPct / 100).toFixed(4))
  return {
    type: 'math',
    op: '*',
    left: base,
    right: { type: 'number', value: factor },
  }
}

export interface StrategyBuilderProps {
  signedIn: boolean
  /** True when another backtest is already running or queued. */
  hasActiveJob?: boolean
  onQueued: () => void
  onClose: () => void
}

/**
 * Dynamic 4-card visual strategy builder for `/backtests`:
 * 1. Entry Rules (`GroupView` + saved-scan preset loader)
 * 2. Initial Stop-Loss (Structure/Candle Low, ATR, Fixed %, or Custom Expression)
 * 3. Exit & Trade Management (Target, Trail, Breakeven, Partial Exit, Optional Holding Days, Exit Rules)
 * 4. Position Sizing & Costs
 */
export function StrategyBuilder({
  signedIn,
  hasActiveJob = false,
  onQueued,
  onClose,
}: StrategyBuilderProps) {
  const catalogQuery = useCatalog()
  const catalog = catalogQuery.data
  const starterScans = useScans()
  const myScans = useMyScans(signedIn)

  const [name, setName] = useState('Custom Strategy')
  const [selectedScanKey, setSelectedScanKey] = useState('')
  const [entryTree, setEntryTree] = useState<Node>(EMPTY_GROUP)

  // Card 2: Dynamic Initial Stop-Loss
  const [stopMode, setStopMode] = useState<StopMode>('structure_low')
  const [stopLookback, setStopLookback] = useState('1')
  const [stopBufferPct, setStopBufferPct] = useState('0.5')
  const [stopValue, setStopValue] = useState('2')
  const [stopExpr, setStopExpr] = useState<Node | null>(null)

  // Card 3: Exit & Trade Management
  const [targetMode, setTargetMode] = useState<TargetMode>('rr_multiple')
  const [targetValue, setTargetValue] = useState('2')
  const [trailMode, setTrailMode] = useState<TrailMode>('none')
  const [trailValue, setTrailValue] = useState('2')
  const [tslTree, setTslTree] = useState<Node>(EMPTY_GROUP)
  const [breakevenEnabled, setBreakevenEnabled] = useState(false)
  const [breakevenR, setBreakevenR] = useState('1')
  const [partialEnabled, setPartialEnabled] = useState(false)
  const [partialFraction, setPartialFraction] = useState('0.5')
  const [partialR, setPartialR] = useState('1')
  const [moveBeAfterPartial, setMoveBeAfterPartial] = useState(true)
  const [limitHoldingDays, setLimitHoldingDays] = useState(false)
  const [maxHoldingDays, setMaxHoldingDays] = useState('')
  const [exitRulesEnabled, setExitRulesEnabled] = useState(false)
  const [exitTree, setExitTree] = useState<Node>(EMPTY_GROUP)

  // Card 4: Position Sizing & Costs
  const [capital, setCapital] = useState('500000')
  const [riskPercent, setRiskPercent] = useState('1')
  const [maxPositions, setMaxPositions] = useState('5')
  const [maxAllocation, setMaxAllocation] = useState('25')
  const [maxHeat, setMaxHeat] = useState('5')
  const [fixedAmount, setFixedAmount] = useState('')
  const [compoundingMode, setCompoundingMode] = useState<'fixed' | 'continuous' | 'step_ratio'>(
    'continuous',
  )
  const [stepRatio, setStepRatio] = useState('2')
  const [includeDividends, setIncludeDividends] = useState(true)

  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const edit = useMemo(() => (catalog ? { catalog, saved: [] } : undefined), [catalog])
  const emptyLines = useMemo(() => new Map<string, string>(), [])

  const scanOptions = useMemo(
    () => [
      ...(starterScans.data ?? []).map((s) => ({
        key: `lib:${s.id}`,
        label: `${s.name} (Starter)`,
        name: s.name,
        condition: s.condition,
      })),
      ...(myScans.data ?? []).map((s) => ({
        key: `mine:${String(s.id)}`,
        label: `${s.name} (My scan)`,
        name: s.name,
        condition: s.condition,
      })),
    ],
    [starterScans.data, myScans.data],
  )

  function loadScanPreset(key: string) {
    setSelectedScanKey(key)
    const chosen = scanOptions.find((o) => o.key === key)
    if (!chosen) return
    const parsed = parseTree(chosen.condition)
    if (!parsed.ok) {
      setError('Could not load that scan into the visual builder.')
      return
    }
    setName(chosen.name)
    setEntryTree(parsed.tree)
    setError(null)
  }

  const stopSummary = useMemo(() => {
    if (stopMode === 'structure_low') {
      const lb = Math.max(1, Number(stopLookback) || 1)
      const buf = Number(stopBufferPct) || 0
      const base = lb <= 1 ? 'signal-bar Low' : `${String(lb)}-day lowest Low`
      return buf > 0 ? `${base} − ${String(buf)}%` : base
    }
    if (stopMode === 'atr') return `Entry − ${stopValue} × ATR(14)`
    if (stopMode === 'percentage') return `Entry − ${stopValue}%`
    if (stopExpr === null) return 'not selected'
    return catalog ? describeOperand(stopExpr, catalog) : 'custom expression'
  }, [stopMode, stopLookback, stopBufferPct, stopValue, stopExpr, catalog])

  async function submit() {
    setError(null)
    if (name.trim().length < 3) {
      setError('Strategy name must be at least 3 characters.')
      return
    }
    if (entryTree.type === 'group' && entryTree.children.length === 0) {
      setError('Add at least one entry rule (or load a saved scan).')
      return
    }
    let parsedHolding: number | null = null
    if (limitHoldingDays) {
      const n = Number(maxHoldingDays)
      if (!Number.isInteger(n) || n < 1) {
        setError('Max holding days must be a whole number of 1 or more.')
        return
      }
      parsedHolding = n
    }

    const exitRules: Node[] = []
    if (trailMode === 'custom_rule' && tslTree.type === 'group' && tslTree.children.length > 0) {
      exitRules.push(tslTree)
    }
    if (exitRulesEnabled && exitTree.type === 'group' && exitTree.children.length > 0) {
      exitRules.push(exitTree)
    }

    const exit: Record<string, unknown> = {
      target_type: targetMode,
      target_value: targetMode === 'none' ? null : Number(targetValue),
      trailing_stop_type: trailMode === 'custom_rule' ? 'none' : trailMode,
      trailing_stop_value:
        trailMode === 'none' || trailMode === 'custom_rule' ? null : Number(trailValue),
      move_to_breakeven_at_r: breakevenEnabled ? Number(breakevenR) : null,
      max_holding_days: parsedHolding,
      partial_exit: partialEnabled
        ? {
            exit_fraction: Number(partialFraction),
            trigger_type: 'rr_multiple',
            trigger_value: Number(partialR),
            move_sl_to_breakeven_after_partial: moveBeAfterPartial,
          }
        : null,
      exit_rules: exitRules,
    }
    if (stopMode === 'structure_low') {
      exit.stop_loss_type = 'expression'
      exit.stop_loss_expr = buildStructureStop(Number(stopLookback) || 1, Number(stopBufferPct) || 0)
    } else if (stopMode === 'expression') {
      if (stopExpr === null) {
        setError('Select an initial stop-loss expression.')
        return
      }
      exit.stop_loss_type = 'expression'
      exit.stop_loss_expr = stopExpr
    } else {
      exit.stop_loss_type = stopMode
      exit.stop_loss_value = Number(stopValue)
    }

    const sizing: Record<string, unknown> = {
      risk_percent: Number(riskPercent),
      max_positions: Number(maxPositions),
      max_allocation_percent: Number(maxAllocation),
      max_portfolio_heat_percent: Number(maxHeat),
      fixed_amount: fixedAmount.trim() === '' ? null : Number(fixedAmount),
      compounding_mode: compoundingMode,
      step_ratio: compoundingMode === 'step_ratio' ? Number(stepRatio) : null,
    }

    setSubmitting(true)
    try {
      await apiPost<BacktestJobResponse>('/api/backtests/jobs', {
        name: name.trim(),
        strategy: {
          name: name.trim(),
          description: 'Built via dynamic Strategy Builder',
          entry: { condition: entryTree },
          exit,
          sizing,
        },
        capital: Number(capital),
        include_dividends: includeDividends,
      })
      onQueued()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not queue backtest job.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section aria-label="New backtest" className="grid gap-4 rounded-lg border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">New Backtest</h2>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>

      {/* Plain-English live summary strip */}
      <p className="rounded-md bg-muted/60 px-3 py-2 text-xs text-muted-foreground">
        Enter at next open · Initial stop: <span className="font-medium text-foreground">{stopSummary}</span> ·{' '}
        Target:{' '}
        <span className="font-medium text-foreground">
          {targetMode === 'none'
            ? 'None'
            : targetMode === 'rr_multiple'
              ? `${targetValue}R`
              : `${targetValue}%`}
        </span>{' '}
        · Holding:{' '}
        <span className="font-medium text-foreground">
          {limitHoldingDays && maxHoldingDays.trim() !== ''
            ? `max ${maxHoldingDays} sessions`
            : 'no time limit'}
        </span>{' '}
        · Risk <span className="font-medium text-foreground">{riskPercent}%</span>
      </p>

      <label className="grid gap-1 sm:max-w-md">
        <span className="font-medium">Strategy name</span>
        <input
          className="rounded border bg-background px-2 py-1.5"
          value={name}
          onChange={(e) => {
            setName(e.target.value)
          }}
        />
      </label>

      {/* Card 1: Entry Rules */}
      <div className="grid gap-3 rounded-lg border p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold">1. Entry Rules</h3>
          <select
            aria-label="Load entry rules from saved scan"
            className="rounded border bg-background px-2 py-1 text-xs"
            value={selectedScanKey}
            onChange={(e) => {
              loadScanPreset(e.target.value)
            }}
          >
            <option value="">Load from saved scan…</option>
            {scanOptions.map((opt) => (
              <option key={opt.key} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <GroupView
          tree={entryTree}
          onChange={setEntryTree}
          lines={emptyLines}
          partCounts={undefined}
          selectedSeries={['EQ']}
          outdated={false}
          edit={edit}
        />
      </div>

      {/* Card 2: Dynamic Initial Stop-Loss */}
      <div className="grid gap-3 rounded-lg border p-3">
        <h3 className="font-semibold">2. Initial Stop-Loss</h3>
        <div className="grid gap-2 sm:grid-cols-3">
          <label className="grid gap-1">
            <span>Stop type</span>
            <select
              className="rounded border bg-background px-2 py-1.5"
              value={stopMode}
              onChange={(e) => {
                setStopMode(e.target.value as StopMode)
              }}
            >
              <option value="structure_low">Signal bar / N-day Low</option>
              <option value="atr">Volatility (ATR multiple)</option>
              <option value="percentage">Fixed % below entry</option>
              <option value="expression">Custom expression</option>
            </select>
          </label>
          {stopMode === 'structure_low' && (
            <>
              <label className="grid gap-1">
                <span>Lookback bars (1 = signal bar)</span>
                <input
                  type="number"
                  min={1}
                  className="rounded border bg-background px-2 py-1.5"
                  value={stopLookback}
                  onChange={(e) => {
                    setStopLookback(e.target.value)
                  }}
                />
              </label>
              <label className="grid gap-1">
                <span>Buffer below low (%)</span>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  className="rounded border bg-background px-2 py-1.5"
                  value={stopBufferPct}
                  onChange={(e) => {
                    setStopBufferPct(e.target.value)
                  }}
                />
              </label>
            </>
          )}
          {(stopMode === 'atr' || stopMode === 'percentage') && (
            <label className="grid gap-1">
              <span>{stopMode === 'atr' ? 'ATR(14) multiplier' : 'Stop %'}</span>
              <input
                type="number"
                step="0.1"
                min={0.1}
                className="rounded border bg-background px-2 py-1.5"
                value={stopValue}
                onChange={(e) => {
                  setStopValue(e.target.value)
                }}
              />
            </label>
          )}
          {stopMode === 'expression' && catalog && (
            <div className="flex flex-wrap items-center gap-1.5 sm:col-span-3">
              {stopExpr === null ? (
                <OperandPicker
                  catalog={catalog}
                  side="Stop"
                  triggerText="Select stop expression"
                  onPick={setStopExpr}
                />
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-1.5 rounded-md border bg-muted/25 px-3 py-2">
                    <OperandBody
                      catalog={catalog}
                      node={stopExpr}
                      side="Stop"
                      onChange={setStopExpr}
                    />
                    <OperationMenu
                      catalog={catalog}
                      label="Stop expression"
                      onMath={(op: MathOp) => {
                        setStopExpr({
                          type: 'math',
                          op,
                          left: stopExpr,
                          right: { type: 'number', value: 1 },
                        })
                      }}
                      onWrapBracket={() => {
                        setStopExpr({
                          type: 'math',
                          op: '+',
                          left: stopExpr,
                          right: { type: 'number', value: 0 },
                        })
                      }}
                      onRemoveRight={
                        stopExpr.type === 'math'
                          ? () => {
                              setStopExpr(stopExpr.left)
                            }
                          : undefined
                      }
                    />
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setStopExpr(null)
                    }}
                  >
                    Clear
                  </Button>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Card 3: Exit & Trade Management */}
      <div className="grid gap-3 rounded-lg border p-3">
        <h3 className="font-semibold">3. Exit &amp; Trade Management</h3>
        <div className="grid gap-2 sm:grid-cols-4">
          <label className="grid gap-1">
            <span>Profit target</span>
            <select
              className="rounded border bg-background px-2 py-1.5"
              value={targetMode}
              onChange={(e) => {
                setTargetMode(e.target.value as TargetMode)
              }}
            >
              <option value="none">None (let winners run)</option>
              <option value="rr_multiple">R-Multiple</option>
              <option value="percentage">Fixed %</option>
            </select>
          </label>
          {targetMode !== 'none' && (
            <label className="grid gap-1">
              <span>{targetMode === 'rr_multiple' ? 'Target R' : 'Target %'}</span>
              <input
                type="number"
                step="0.5"
                min={0.1}
                className="rounded border bg-background px-2 py-1.5"
                value={targetValue}
                onChange={(e) => {
                  setTargetValue(e.target.value)
                }}
              />
            </label>
          )}
          <label className="grid gap-1">
            <span>Trailing stop</span>
            <select
              className="rounded border bg-background px-2 py-1.5"
              value={trailMode}
              onChange={(e) => {
                setTrailMode(e.target.value as TrailMode)
              }}
            >
              <option value="none">None</option>
              <option value="atr">ATR trail</option>
              <option value="percentage">Fixed % trail</option>
              <option value="custom_rule">Custom condition</option>
            </select>
          </label>
          {trailMode !== 'none' && trailMode !== 'custom_rule' && (
            <label className="grid gap-1">
              <span>{trailMode === 'atr' ? 'Trail ATR mult' : 'Trail %'}</span>
              <input
                type="number"
                step="0.1"
                min={0.1}
                className="rounded border bg-background px-2 py-1.5"
                value={trailValue}
                onChange={(e) => {
                  setTrailValue(e.target.value)
                }}
              />
            </label>
          )}
        </div>

        {trailMode === 'custom_rule' && (
          <div className="grid gap-2 rounded border p-2">
            <GroupView
              tree={tslTree}
              onChange={setTslTree}
              lines={emptyLines}
              partCounts={undefined}
              selectedSeries={['EQ']}
              outdated={false}
              edit={edit}
            />
          </div>
        )}

        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={breakevenEnabled}
              onChange={(e) => {
                setBreakevenEnabled(e.target.checked)
              }}
            />
            <span>Move stop to breakeven at R</span>
          </label>
          {breakevenEnabled && (
            <input
              type="number"
              step="0.5"
              min={0.1}
              aria-label="Breakeven trigger R"
              className="w-20 rounded border bg-background px-2 py-1"
              value={breakevenR}
              onChange={(e) => {
                setBreakevenR(e.target.value)
              }}
            />
          )}

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={limitHoldingDays}
              onChange={(e) => {
                setLimitHoldingDays(e.target.checked)
              }}
            />
            <span>Limit max holding days</span>
          </label>
          {limitHoldingDays && (
            <input
              type="number"
              min={1}
              step={1}
              aria-label="Max holding days"
              placeholder="Sessions"
              className="w-24 rounded border bg-background px-2 py-1"
              value={maxHoldingDays}
              onChange={(e) => {
                setMaxHoldingDays(e.target.value)
              }}
            />
          )}

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={partialEnabled}
              onChange={(e) => {
                setPartialEnabled(e.target.checked)
              }}
            />
            <span>1 partial exit</span>
          </label>

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={exitRulesEnabled}
              onChange={(e) => {
                setExitRulesEnabled(e.target.checked)
              }}
            />
            <span>Custom exit rules</span>
          </label>
        </div>

        {partialEnabled && (
          <div className="grid gap-2 rounded border p-2 sm:grid-cols-3">
            <label className="grid gap-1">
              <span>Partial fraction</span>
              <input
                type="number"
                step="0.1"
                className="rounded border bg-background px-2 py-1"
                value={partialFraction}
                onChange={(e) => {
                  setPartialFraction(e.target.value)
                }}
              />
            </label>
            <label className="grid gap-1">
              <span>Trigger (R)</span>
              <input
                type="number"
                step="0.5"
                className="rounded border bg-background px-2 py-1"
                value={partialR}
                onChange={(e) => {
                  setPartialR(e.target.value)
                }}
              />
            </label>
            <label className="flex items-center gap-2 pt-5">
              <input
                type="checkbox"
                checked={moveBeAfterPartial}
                onChange={(e) => {
                  setMoveBeAfterPartial(e.target.checked)
                }}
              />
              <span>Move SL to breakeven</span>
            </label>
          </div>
        )}

        {exitRulesEnabled && (
          <div className="rounded border p-2">
            <GroupView
              tree={exitTree}
              onChange={setExitTree}
              lines={emptyLines}
              partCounts={undefined}
              selectedSeries={['EQ']}
              outdated={false}
              edit={edit}
            />
          </div>
        )}
      </div>

      {/* Card 4: Position Sizing & Costs */}
      <div className="grid gap-3 rounded-lg border p-3">
        <h3 className="font-semibold">4. Position Sizing &amp; Costs</h3>
        <div className="grid gap-2 sm:grid-cols-4">
          <label className="grid gap-1">
            <span>Capital (₹)</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1.5"
              value={capital}
              onChange={(e) => {
                setCapital(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Risk %</span>
            <input
              type="number"
              step="0.1"
              className="rounded border bg-background px-2 py-1.5"
              value={riskPercent}
              onChange={(e) => {
                setRiskPercent(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max positions</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1.5"
              value={maxPositions}
              onChange={(e) => {
                setMaxPositions(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max allocation %</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1.5"
              value={maxAllocation}
              onChange={(e) => {
                setMaxAllocation(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max heat %</span>
            <input
              type="number"
              step="0.5"
              className="rounded border bg-background px-2 py-1.5"
              value={maxHeat}
              onChange={(e) => {
                setMaxHeat(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Fixed cap (optional)</span>
            <input
              type="number"
              placeholder="No cap"
              className="rounded border bg-background px-2 py-1.5"
              value={fixedAmount}
              onChange={(e) => {
                setFixedAmount(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Compounding</span>
            <select
              className="rounded border bg-background px-2 py-1.5"
              value={compoundingMode}
              onChange={(e) => {
                setCompoundingMode(e.target.value as 'fixed' | 'continuous' | 'step_ratio')
              }}
            >
              <option value="continuous">Continuous</option>
              <option value="fixed">Fixed</option>
              <option value="step_ratio">Step ratio</option>
            </select>
          </label>
          {compoundingMode === 'step_ratio' && (
            <label className="grid gap-1">
              <span>Step ratio (.5 / .0)</span>
              <input
                type="number"
                step="0.5"
                className="rounded border bg-background px-2 py-1.5"
                value={stepRatio}
                onChange={(e) => {
                  setStepRatio(e.target.value)
                }}
              />
            </label>
          )}
        </div>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={includeDividends}
            onChange={(e) => {
              setIncludeDividends(e.target.checked)
            }}
          />
          <span>Include cash dividends</span>
        </label>
      </div>

      {error !== null && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-400">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          disabled={submitting}
          onClick={() => {
            void submit()
          }}
        >
          {submitting ? 'Starting…' : 'Run Backtest'}
        </Button>
        {hasActiveJob && (
          <p role="status" className="text-xs text-amber-700 dark:text-amber-400">
            A backtest is already running — this run will be added to the queue and start next.
          </p>
        )}
      </div>
    </section>
  )
}
