import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { IntentSweepPoint } from '../../api/types'

export function ThresholdSweepChart({
  sweep,
  configured,
  best,
}: {
  sweep: IntentSweepPoint[] | undefined
  configured?: number
  best?: number
}) {
  if (!sweep || sweep.length === 0) return <p className="muted">No threshold sweep</p>
  return (
    <div className="chart" role="img" aria-label="Threshold sweep chart">
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={sweep} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="threshold" type="number" domain={['dataMin', 'dataMax']} />
          <YAxis domain={[0, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}%`} />
          <Tooltip formatter={(v) => (typeof v === 'number' ? `${(v * 100).toFixed(1)}%` : String(v))} />
          <Legend />
          <Line type="monotone" dataKey="macro_f1" name="Macro F1" stroke="#2563eb" dot={false} isAnimationActive={false} />
          <Line type="monotone" dataKey="accuracy" name="Accuracy" stroke="#16a34a" dot={false} isAnimationActive={false} />
          <Line type="monotone" dataKey="false_rejection" name="False rejection" stroke="#dc2626" dot={false} isAnimationActive={false} />
          {configured !== undefined && (
            <ReferenceLine x={configured} stroke="#6b7280" strokeDasharray="4 2" label={{ value: 'configured', position: 'top', fontSize: 11 }} />
          )}
          {best !== undefined && (
            <ReferenceLine x={best} stroke="#d97706" strokeDasharray="4 2" label={{ value: 'best', position: 'insideTopRight', fontSize: 11 }} />
          )}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
