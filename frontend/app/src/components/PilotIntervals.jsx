import { pilotIntervals } from '../lib/pilotReview.js'

const percent = value => value.toLocaleString('ru-RU', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
}) + ' %'

function Interval({ title, ratio, interval, note }) {
  return <div className="pilot-interval">
    <strong>{title}</strong>
    {interval ? <>
      <p>{ratio}: {interval.k} / {interval.n} = <strong>{percent(interval.percent)}</strong></p>
      <p>95% ДИ: {percent(interval.low)} – {percent(interval.high)}</p>
      <div className="pilot-scale" aria-hidden="true">
        <span className="pilot-range" style={{ left: interval.low + '%', right: (100 - interval.high) + '%' }} />
        <span className="pilot-point" style={{ left: interval.percent + '%' }} />
        <span className="pilot-threshold" style={{ left: interval.threshold + '%' }} />
      </div>
      <div className="pilot-axis pilot-note"><span>0 %</span><span>Порог: {interval.threshold} %</span><span>100 %</span></div>
    </> : <p>{ratio}: нет данных, N1 = 0.</p>}
    <p>{note}</p>
  </div>
}

export function PilotIntervals({ data }) {
  const result = pilotIntervals(data)
  if (!result) return null
  if (result.issue) return <p><strong>{result.issue}</strong></p>
  return <>
    <h3>Доли и 95% доверительные интервалы Уилсона</h3>
    <p className="pilot-note">Точка показывает долю, отрезок обозначает интервал, пунктир отмечает порог. Границы сравниваются до округления.</p>
    <Interval title="H1 · Первая закупка" ratio="N1 / N0" interval={result.h1} note={result.h1Note} />
    <Interval title="H2 · Самостоятельный повтор" ratio="N2 / N1" interval={result.h2} note={result.h2Note} />
    <p className="pilot-note">Это не итог пилота. До принятия решения сверьте с протоколом заранее фиксированный объём выборки N и проверьте влияние пропусков.</p>
  </>
}
