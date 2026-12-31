import { pilotIntervals } from './pilotReview.js'

const show = n => n.toFixed(2).replace('.', ',') + ' %'

function describe(title, interval, note) {
  if (!interval) return title + ': нет данных. ' + note
  return title + ': ' + interval.k + ' / ' + interval.n + ' = ' + show(interval.percent) +
    '. 95% ДИ Уилсона: ' + show(interval.low) + ' – ' + show(interval.high) +
    '. Порог: ' + interval.threshold + ' %. ' + note
}

// No labels from the API, free text, event IDs or membership lists in either file.
export function pilotFiles(row) {
  const stats = pilotIntervals(row)
  if (!stats || stats.issue) return null
  const { n0, n1, n2 } = row
  // The three disjoint outcomes, not just the displayed denominators, must be safe.
  if (n0 < 5 || [n0 - n1, n1 - n2, n2].some(n => n > 0 && n < 5))
    return { blocked: 'Выгрузка скрыта: в одной из групп исходов менее пяти семей.' }
  return {
    csv: '\uFEFFN0;N1;N2\r\n' + [n0, n1, n2].join(';') + '\r\n',
    md: [
      '# ПродуктыДома · Основная волна · Проект отчёта',
      'Внутренняя сверка. Это не итоговое решение. Одна выбранная когорта, без объединения версий.',
      'Сборка ___ · версия согласия ___ · дата среза ___ · утверждённый объём N ___',
      describe('H1 · Первая закупка за 168 часов', stats.h1, stats.h1Note),
      describe('H2 · Самостоятельный повтор за 336 часов от первой закупки', stats.h2, stats.h2Note),
      'Сравнение до округления. Сверить плановое N со стартами, пропуски и причины выбытия с журналом.',
      'Проверить влияние пропусков, ограничения и возможность восстановления малых групп по другим выгрузкам.',
      'Инциденты ___ · ограничения ___ · решение по H1 и H2 ___ · проверил ___ · дата ___',
    ].join('\n\n') + '\n',
  }
}
