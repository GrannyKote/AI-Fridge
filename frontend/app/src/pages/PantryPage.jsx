import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { replayMessage } from '../lib/receiptReview.js'
import { StockHistory } from '../components/StockHistory.jsx'
import { Link, useSearchParams } from 'react-router-dom'
import { clearFilters, filteredProducts } from '../lib/pantryFilters.js'
import { useAuth } from '../auth/useAuth.js'
import { AddProductDialog } from '../components/AddProductDialog.jsx'
import { VoiceConsume } from '../components/VoiceConsume.jsx'
import { AppHeader } from '../components/AppHeader.jsx'
import { BulkConsumeDialog } from '../components/BulkConsumeDialog.jsx'
import { ConsumeDialog } from '../components/ConsumeDialog.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { PageState } from '../components/PageState.jsx'
import { ProductCard } from '../components/ProductCard.jsx'
import { BulkWasteDialog } from '../components/BulkWasteDialog.jsx'
import { WasteDialog } from '../components/WasteDialog.jsx'
import { CheckIcon, ClockIcon, PlusIcon, SearchIcon, WarningIcon } from '../components/icons.jsx'
import {
  addPantryItem,
  displayProductName,
  formatAmount,
  mergeMatchingProducts,
  removePantryLot,
  replacePantryLot,
  statusOf,
  expiryGroup,
} from '../lib/pantry.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { useHorizontalScroll } from '../lib/useHorizontalScroll.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'

const GROUPS = [
  { key: 'expired', title: 'Просрочено', icon: <WarningIcon /> },
  { key: 'soon', title: 'Скоро испортится', icon: <ClockIcon /> },
  { key: 'estimated', title: 'Расчётный срок', icon: <ClockIcon /> },
  { key: 'unknown', title: 'Уточнить срок', icon: <ClockIcon /> },
  { key: 'fresh', title: 'Свежие', icon: <CheckIcon /> },
]

export default function PantryPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id
  const [search, setSearch] = useSearchParams()

  const [categories, setCategories] = useState([])
  const [places, setPlaces] = useState([])
  const [units, setUnits] = useState([])
  const [products, setProducts] = useState([])
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [activeCategory, setActiveCategory] = useState('all')
  const [activePlace, setActivePlace] = useState('all')
  const [addOpen, setAddOpen] = useState(false)
  const [editTarget, setEditTarget] = useState(null)
  const [consumeTarget, setConsumeTarget] = useState(null)
  const [wasteTarget, setWasteTarget] = useState(null)
  const [selectedIds, setSelectedIds] = useState(() => new Set())
  const [moving, setMoving] = useState(false)
  const [bulkConsumeOpen, setBulkConsumeOpen] = useState(false)
  const [bulkWasteOpen, setBulkWasteOpen] = useState(false)
  const [toast, setToast] = useToast()

  const multiSelected = selectedIds.size >= 2
  const categoryChipsRef = useHorizontalScroll()
  const placeChipsRef = useHorizontalScroll()
  const loadTicket = useRef(0)

  const load = useCallback(
    async (silent = false) => {
      const ticket = ++loadTicket.current

      if (!groupId) {
        setState('error')
        setError('У пользователя нет группы, кладовую показать не получится')
        return
      }

      if (silent !== true) {
        setState('loading')
      }

      try {
        const [categoryList, placeList, unitList, productList] = await Promise.all([
          pantryApi.categories(),
          pantryApi.places(),
          pantryApi.units(),
          pantryApi.products(groupId),
        ])
        if (ticket !== loadTicket.current) {
          return
        }
        setCategories(categoryList)
        setPlaces(placeList)
        setUnits(unitList)
        setProducts(mergeMatchingProducts(productList))
        setState('ready')
      } catch (loadError) {
        if (ticket !== loadTicket.current) {
          return
        }
        setError(loadError.message)
        setState('error')
      }
    },
    [groupId],
  )

  useEffect(() => {
    load()
  }, [load])

  usePurchaseChanged(useCallback(() => load(true), [load]))

  const stats = useMemo(() => {
    const counters = { total: products.length, soon: 0, expired: 0, unknown: 0 }

    for (const product of products) {
      const status = statusOf(product)
      if (status !== 'fresh') {
        counters[status] += 1
      }
    }

    return counters
  }, [products])

  const visible = useMemo(() => filteredProducts(products, {
    query, category:activeCategory, place:activePlace,
  }), [products, query, activeCategory, activePlace])

  function resetFilters() {
    setQuery(clearFilters.query)
    setActiveCategory(clearFilters.category)
    setActivePlace(clearFilters.place)
    categoryChipsRef.current?.scrollTo({ left: 0 })
    placeChipsRef.current?.scrollTo({ left: 0 })
  }

  async function refreshCategories() {
    try {
      setCategories(await pantryApi.categories())
    } catch {
      // не критично: список категорий обновится при следующей загрузке
    }
  }

  function closeAdd() {
    setAddOpen(false)
    if (search.has('add')) setSearch({}, { replace: true })
  }

  async function handleCreated(item) {
    closeAdd()
    setProducts((current) => addPantryItem(current, item))
    setToast(`«${displayProductName(item.name)}» добавлен`)
    notifyPurchaseChanged()
    await refreshCategories()
  }

  async function handleUpdated(previous, item) {
    setEditTarget(null)
    notifyPurchaseChanged()

    const renamed =
      displayProductName(previous.name).trim().toLowerCase() !==
      displayProductName(item.name).trim().toLowerCase()

    setProducts((current) => {
      const withoutPrevious = removePantryLot(current, previous)
      return addPantryItem(withoutPrevious, item)
    })

    setToast(
      renamed
        ? `«${displayProductName(item.name)}» сохранён, старая запись убрана`
        : `«${displayProductName(item.name)}» обновлён`,
    )
    await refreshCategories()
  }

  function toggleSelected(product) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(product.id)) {
        next.delete(product.id)
      } else {
        next.add(product.id)
      }
      return next
    })
  }

  function clearSelection() {
    setSelectedIds(new Set())
  }

  async function moveSelectedToPlace(placeId) {
    if (selectedIds.size === 0 || moving) {
      return
    }

    const place = places.find((entry) => entry.id === placeId)
    const count = selectedIds.size
    setMoving(true)

    try {
      await pantryApi.moveProducts(groupId, {
        item_ids: [...selectedIds],
        storage_place_id: placeId,
      })
      clearSelection()
      await load(true)
      setToast(
        place
          ? `Перенесено в «${place.name}»: ${count}`
          : `Перенесено продуктов: ${count}`,
      )
    } catch (moveError) {
      setToast(moveError.message)
    } finally {
      setMoving(false)
    }
  }

  function handlePlaceFilter(placeId) {
    if (selectedIds.size > 0) {
      moveSelectedToPlace(placeId)
      return
    }

    setActivePlace((current) => (current === placeId ? 'all' : placeId))
  }

  function selectedProducts() {
    return products.filter((product) => selectedIds.has(product.id))
  }

  function startBulkConsume() {
    if (selectedProducts().length < 2) {
      return
    }

    setBulkConsumeOpen(true)
  }

  function startBulkWaste() {
    if (selectedProducts().length < 2) {
      return
    }

    setBulkWasteOpen(true)
  }

  async function handleBulkConsumed(count) {
    setBulkConsumeOpen(false)
    clearSelection()
    notifyPurchaseChanged()
    await load(true)
    setToast(count === 1 ? 'Продукт употреблён полностью' : `Употреблено продуктов: ${count}`)
  }

  async function handleBulkWasted(count, reason) {
    setBulkWasteOpen(false)
    clearSelection()
    notifyPurchaseChanged()
    await load(true)

    if (reason === 'mistake') {
      setToast(
        count === 1
          ? 'Ошибочная запись убрана из кладовой'
          : `Убрано ошибочных записей: ${count}`,
      )
      return
    }

    setToast(count === 1 ? 'Продукт списан полностью' : `Списано продуктов: ${count}`)
  }

  function handleCardAction(product, action) {
    if (multiSelected) {
      return
    }

    if (action === 'use') {
      setConsumeTarget(product)
    } else {
      setWasteTarget(product)
    }
  }

  function handleEditProduct(product) {
    if (multiSelected) {
      return
    }

    setEditTarget(product)
  }

  function replaceProduct(item) {
    setProducts((current) => replacePantryLot(current, item))
  }

  function dropProduct(item) {
    setProducts((current) => removePantryLot(current, item))
    setSelectedIds((current) => {
      if (!current.has(item.id)) {
        return current
      }
      const next = new Set(current)
      next.delete(item.id)
      return next
    })
  }

  function handleConsumed(item) {
    setConsumeTarget(null)
    notifyPurchaseChanged()

    // Продукт закончился — карточке в кладовой больше не место.
    if (item.is_over) {
      dropProduct(item)
      setToast(
        item.is_consumed
          ? `«${displayProductName(item.name)}» употреблён полностью`
          : `«${displayProductName(item.name)}» закончился`,
      )
      return
    }

    replaceProduct(item)
    setToast(`Осталось ${formatAmount(item)} «${displayProductName(item.name)}»`)
  }

  function handleWasted(item, reason) {
    setWasteTarget(null)
    notifyPurchaseChanged()

    if (reason === 'mistake') {
      dropProduct(item)
      setToast(`«${displayProductName(item.name)}» убран как ошибочная запись`)
      return
    }

    if (item.is_over) {
      dropProduct(item)
      setToast(`«${displayProductName(item.name)}» списан полностью`)
      return
    }

    replaceProduct(item)
    setToast(`Осталось ${formatAmount(item)} «${displayProductName(item.name)}»`)
  }

  function closeConsumeDialog() {
    setConsumeTarget(null)
  }

  function closeWasteDialog() {
    setWasteTarget(null)
  }

  return (
    <div className="pantry pantry--list pantry--stock">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          {state === 'ready' && products.length > 0 && <>
            <section className="stats" aria-label="Сводка по кладовой">
              <article className="stat">
                <p className="stat__value">{stats.total}</p>
                <p className="stat__label">Позиций</p>
              </article>
              <article className="stat">
                <p className="stat__value stat__value--warning">{stats.soon}</p>
                <p className="stat__label">Истекает</p>
              </article>
              <article className="stat">
                <p className="stat__value stat__value--danger">{stats.expired}</p>
                <p className="stat__label">Просрочено</p>
              </article>
            </section>

            <form className="search" role="search" onSubmit={(event) => event.preventDefault()}>
              <SearchIcon className="search__icon" />
              <input
                className="search__input"
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Поиск продукта..."
                autoComplete="off"
                aria-label="Поиск продукта"
              />
              <button className="btn btn--primary search__add" type="button"
                aria-label="Добавить продукт" title="Добавить продукт" onClick={() => setAddOpen(true)}>
                <PlusIcon />
                <span>Добавить продукт</span>
              </button>
            </form>

            {state === 'ready' && products.length > 0 && <VoiceConsume key={groupId}
              groupId={groupId} products={products} onConsumed={handleConsumed}
              onWasted={handleWasted} onRefresh={() => load(true)} />}

            <div className="filters">
              {visible.length > 0 && (query || activeCategory !== 'all' || activePlace !== 'all') &&
                <button type="button" className="chip" onClick={resetFilters}>Сбросить поиск и фильтры</button>}
              <nav className="chips" aria-label="Категории" ref={categoryChipsRef}>
                <button
                  className={`chip${activeCategory === 'all' ? ' is-active' : ''}`}
                  aria-pressed={activeCategory === 'all'}
                  type="button"
                  onClick={() => setActiveCategory('all')}
                >
                  Все
                </button>
                {categories.map((category) => (
                  <button
                    key={category.id}
                    className={`chip${activeCategory === category.id ? ' is-active' : ''}`}
                    aria-pressed={activeCategory === category.id}
                    type="button"
                    onClick={() =>
                      setActiveCategory((current) => (current === category.id ? 'all' : category.id))
                    }
                  >
                    {category.name}
                  </button>
                ))}
              </nav>

              <nav className="chips" aria-label="Места хранения" ref={placeChipsRef}>
                <button
                  className={`chip${activePlace === 'all' && selectedIds.size === 0 ? ' is-active' : ''}`}
                  aria-pressed={selectedIds.size ? undefined : activePlace === 'all'}
                  type="button"
                  onClick={() => {
                    if (selectedIds.size > 0) {
                      clearSelection()
                      return
                    }
                    setActivePlace('all')
                  }}
                >
                  {selectedIds.size > 0 ? 'Снять выбор' : 'Все'}
                </button>
                {places.map((place) => (
                  <button
                    key={place.id}
                    className={`chip${
                      selectedIds.size === 0 && activePlace === place.id ? ' is-active' : ''
                    }${selectedIds.size > 0 ? ' chip--move' : ''}`}
                    type="button"
                    disabled={moving}
                    aria-pressed={selectedIds.size ? undefined : activePlace === place.id}
                    aria-label={selectedIds.size ? `Перенести выбранные: ${place.name}` : undefined}
                    onClick={() => handlePlaceFilter(place.id)}
                  >
                    {place.name}
                  </button>
                ))}
              </nav>
            </div>

            {selectedIds.size > 0 && (
              <div className="selection">
                <p className="selection-hint" role="status">
                  Выбрано: {selectedIds.size}. Нажмите место хранения, чтобы перенести.
                </p>
                {multiSelected && (
                  <div className="selection__actions">
                    <button className="btn btn--ghost" type="button" onClick={startBulkConsume}
                      aria-label={`Употребить выбранные, ${selectedIds.size}`}>Употребить</button>
                    <button className="btn btn--ghost" type="button" onClick={startBulkWaste}
                      aria-label={`Списать выбранные, ${selectedIds.size}`}>Списать</button>
                  </div>
                )}
              </div>
            )}

          </>}
          {state === 'loading' && <PageState loading title="Загружаем кладовую…" />}

          {state === 'error' && (
            <PageState title="Кладовая не загрузилась" detail={error} onRetry={() => load()} />
          )}

          {state === 'ready' && (
            <>
              {visible.length > 0 && <div className="groups">
                {GROUPS.map((group) => {
                  const items = visible.filter((product) => expiryGroup(product) === group.key)

                  if (items.length === 0) {
                    return null
                  }

                  return (
                    <section className={`group group--${group.key}`} key={group.key}>
                      <h2 className="group__head">
                        {group.icon}
                        {group.title} · {items.length}
                      </h2>
                      <div className="group__list">
                        {items.map((product) => (
                          <ProductCard
                            key={product.id}
                            product={product}
                            selected={selectedIds.has(product.id)}
                            actionsDisabled={multiSelected}
                            onToggleSelect={toggleSelected}
                            onAction={handleCardAction}
                            onEdit={handleEditProduct}
                          />
                        ))}
                      </div>
                    </section>
                  )
                })}
              </div>}
              {products.length === 0 ? (
                <PageState title="Кладовая пуста" detail="Добавьте первый продукт или составьте меню и список покупок.">
                  <button type="button" className="btn btn--primary" onClick={() => setAddOpen(true)}>
                    <PlusIcon />Добавить продукт
                  </button>
                  <Link className="btn btn--ghost" to="/menu">Начать с меню</Link>
                </PageState>
              ) : visible.length === 0 && (
                <PageState title="Ничего не нашлось" detail="Измените запрос или сбросьте фильтры.">
                  <button className="btn btn--ghost" type="button" onClick={resetFilters}>
                    Сбросить поиск и фильтры
                  </button>
                </PageState>
              )}
              <StockHistory groupId={groupId} key={groupId} products={products} />
            </>
          )}
        </main>
      </div>

      <PantryDock />

      {(addOpen || search.get('add') === '1') && state === 'ready' && (
        <AddProductDialog
          groupId={groupId}
          categories={categories}
          products={products}
          units={units}
          places={places}
          onClose={closeAdd}
          onImported={({added, replayed}) => {
            closeAdd()
            setToast(replayed ? replayMessage : 'Добавлено в кладовую: ' + added)
            notifyPurchaseChanged()
          }}
          onCreated={handleCreated}
        />
      )}

      {editTarget && (
        <AddProductDialog
          groupId={groupId}
          categories={categories}
          products={products}
          units={units}
          places={places}
          editProduct={editTarget}
          onClose={() => setEditTarget(null)}
          onUpdated={handleUpdated}
        />
      )}



      {bulkConsumeOpen && (
        <BulkConsumeDialog
          groupId={groupId}
          products={selectedProducts()}
          onClose={() => setBulkConsumeOpen(false)}
          onDone={handleBulkConsumed}
        />
      )}

      {consumeTarget && (
        <ConsumeDialog
          groupId={groupId}
          product={consumeTarget}
          onClose={closeConsumeDialog}
          onConsumed={handleConsumed}
        />
      )}

      {bulkWasteOpen && (
        <BulkWasteDialog
          groupId={groupId}
          products={selectedProducts()}
          onClose={() => setBulkWasteOpen(false)}
          onDone={handleBulkWasted}
        />
      )}

      {wasteTarget && (
        <WasteDialog
          groupId={groupId}
          product={wasteTarget}
          onClose={closeWasteDialog}
          onWasted={handleWasted}
        />
      )}

      <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  )
}
