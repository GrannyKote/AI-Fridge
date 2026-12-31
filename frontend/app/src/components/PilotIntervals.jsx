import { pilotIntervals } from '../lib/pilotReview.js'
import { pilotFiles } from '../lib/pilotExport.js'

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

function ReportFiles({ data }) {
  const files = pilotFiles(data)
  if (!files) return null
  if (files.blocked) return <p className="pilot-note">{files.blocked}</p>
  return <>
    <h3>Сводка для внутренней сверки</h3>
    <p className="pilot-note">Только эта группа. В файлах нет идентификаторов, сборки и версии согласия. Внесите их в протокол отдельно. Перед передачей проверьте, нельзя ли восстановить малые группы по другим отчётам.</p>
    <a className="btn btn--ghost" download="pilot-counts.csv"
      href={'data:text/csv;charset=utf-8,' + encodeURIComponent(files.csv)}>Скачать N0, N1, N2 (CSV)</a>
    <a className="btn btn--ghost" download="pilot-report.md"
      href={'data:text/markdown;charset=utf-8,' + encodeURIComponent(files.md)}>Черновик отчёта H1 и H2 (MD)</a>
  </>
}

export function PilotIntervals({ data, owner = false }) {
  const result = pilotIntervals(data)
  if (!result) return null
  if (result.issue) return <p><strong>{result.issue}</strong></p>
  return <>
    <h3>Доли и 95% доверительные интервалы Уилсона</h3>
    <p className="pilot-note">Точка показывает долю, отрезок обозначает интервал, пунктир отмечает порог. Границы сравниваются до округления.</p>
    <Interval title="H1 · Первая закупка" ratio="N1 / N0" interval={result.h1} note={result.h1Note} />
    <Interval title="H2 · Самостоятельный повтор" ratio="N2 / N1" interval={result.h2} note={result.h2Note} />
    <p className="pilot-note">Это не итог пилота. До принятия решения сверьте с протоколом заранее фиксированный объём выборки N и проверьте влияние пропусков.</p>
    {owner && <ReportFiles data={data} />}
  </>
}
