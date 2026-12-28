import { useState } from 'react'
import { packageKinds, packageTotal, packageUnits, suggestPackages } from '../lib/packages.js'

export function PackageFields({ unit, brand, pack, onChange, disabled = false, needed }) {
  const [reserve, setReserve] = useState('')
  const proposal = suggestPackages(needed, pack, unit, reserve)
  function change(next) {
    onChange({ pack: next, ...(next && { quantity: packageTotal(next, unit) }) })
  }
  return (
    <fieldset className="places form" disabled={disabled}>
      <label className="field">
        <span className="field__label">Бренд</span>
        <input className="field__input" maxLength={128} placeholder="Необязательно"
          value={brand ?? ''} onChange={(e) => onChange({ brand: e.target.value })} />
      </label>
      <label>
        <input type="checkbox" checked={Boolean(pack)} disabled={!unit}
          onChange={(e) => { setReserve(''); change(e.target.checked ? { kind: 'pack', size: '', unit, count: '1' } : null) }} />
        {' '}Указать фасовку
      </label>
      {pack && (
        <>
          <label className="field">
            <span className="field__label">Тип упаковки</span>
            <select className="field__input field__select" value={pack.kind}
              onChange={(e) => change({ ...pack, kind: e.target.value })}>
              {Object.entries(packageKinds).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          {packageUnits(unit).length > 1 && (
            <label className="field">
              <span className="field__label">Единица фасовки</span>
              <select className="field__input field__select" value={pack.unit}
                onChange={(e) => change({ ...pack, unit: e.target.value, size: '' })}>
                {packageUnits(unit).map((u) => <option key={u} value={u}>{u}</option>)}
              </select>
            </label>
          )}
          <div className="dialog__row">
            <label className="field">
              <span className="field__label">В одной, {pack.unit}</span>
              <input className="field__input" inputMode="decimal" value={pack.size}
                onChange={(e) => change({ ...pack, size: e.target.value })} />
            </label>
            <label className="field">
              <span className="field__label">Упаковок</span>
              <input className="field__input" inputMode="numeric" value={pack.count}
                onChange={(e) => change({ ...pack, count: e.target.value })} />
            </label>
          </div>
          {needed > 0 && <>
            <label className="field">
              <span className="field__label">Резерв сверх плана, {unit} · необязательно</span>
              <input className="field__input" inputMode="decimal" placeholder="0" value={reserve}
                onChange={e => setReserve(e.target.value)} />
            </label>
            {proposal ? <>
              <small>По списку {needed} {unit}. Предлагаем {proposal.count} уп. · {proposal.total} {unit}.
                Сверх плана {proposal.surplus} {unit}: резерв {proposal.reserve}, округление {proposal.rounding}.</small>
              <button type="button" className="btn btn--ghost"
                onClick={() => change({...pack, count:String(proposal.count)})}>
                Подставить {proposal.count} уп.
              </button>
            </> : <small>Для подсказки проверьте фасовку и резерв.</small>}
          </>}
          <small aria-live="polite">{packageTotal(pack, unit)
            ? 'Итого: ' + packageTotal(pack, unit) + ' ' + unit + '. Цена указывается за всю партию.'
            : 'Введите размер упаковки и целое число упаковок.'}</small>
        </>
      )}
    </fieldset>
  )
}
