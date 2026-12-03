// Qonun sahifasi: "Reklama to'g'risida"gi Qonunning to'liq matni. Mundarija, qidiruv, moddaga havola,
// iqtibos qilingan xatboshilarni ajratish (?p=2,13), tizim qoidalari bilan bog'lanish.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { SeverityBadge } from '../components/SeverityBadge'
import { Card, INPUT, Chevron, Loading } from '../components/ui'
import { getMeta } from '../lib/api'
import type { Meta } from '../lib/metaFallback'
import { isItem, toChapters, lexLink, norm, LAW, loadLaw, type Alphabet, type Article } from '../lib/law'
import type { Severity } from '../lib/types'

const WORDS = { latn: { modda: 'modda', bob: 'bob' }, cyrl: { modda: 'модда', bob: 'боб' } }

export function LawPage() {
  const { modda: articleParam } = useParams()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const alphabet: Alphabet = params.get('a') === 'cyrl' ? 'cyrl' : 'latn'
  const q = params.get('q') ?? ''
  const s = WORDS[alphabet]
  const highlighted = (params.get('p') ?? '').split(',').filter(Boolean).map(Number)
  const [articles, setArticles] = useState<Article[] | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [toc, setToc] = useState(false) // telefonda
  const list = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    loadLaw(alphabet).then((m) => !cancelled && setArticles(m))
    return () => {
      cancelled = true
    }
  }, [alphabet])

  useEffect(() => {
    getMeta().then(setMeta)
  }, [])

  const chapters = useMemo(() => (articles ? toChapters(articles) : []), [articles])
  const num = articleParam ? Number(articleParam) : null
  const article = articles?.find((m) => m.article === num) ?? null

  // Mundarijada tanlangan modda ko'rinib tursin (faqat ro'yxat ichida aylantiriladi, sahifa emas).
  useEffect(() => {
    const c = list.current
    const el = c?.querySelector<HTMLElement>('[data-faol]')
    if (c && el && (el.offsetTop < c.scrollTop || el.offsetTop > c.scrollTop + c.clientHeight - 40))
      c.scrollTop = el.offsetTop - c.clientHeight / 3
  }, [num, articles])

  // Modda -> unga tayanadigan tizim qoidalari
  const rules = useMemo(() => {
    const r = new Map<number, Meta['qoidalar']>()
    for (const x of meta?.qoidalar ?? []) for (const m of x.moddalar) r.set(m, [...(r.get(m) ?? []), x])
    return r
  }, [meta])

  function param(o: Record<string, string | null>) {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(o)) {
      if (v) p.set(k, v)
      else p.delete(k)
    }
    return p.toString() ? `?${p}` : ''
  }
  const goToArticle = (n: number, keep: { q?: boolean } = {}) =>
    `/qonun/${n}${param({ p: null, q: keep.q ? q : null })}`

  return (
    <div className="space-y-5">
      {/* Sarlavha */}
      <Card className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link to={`/qonun${param({ p: null, q: null })}`} className="text-2xl font-bold tracking-tight hover:text-brand">
            {LAW.title}
          </Link>
          <p className="mt-1 text-sm text-slate-600">
            {LAW.number} · {LAW.date} · {articles?.length ?? 53} modda, {chapters.length || 7} bob · lex.uz rasmiy matni
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg border border-slate-300 p-0.5 text-sm" role="group" aria-label="Alifbo">
            {(['latn', 'cyrl'] as const).map((a) => (
              <button
                key={a}
                type="button"
                onClick={() => setParams(new URLSearchParams(param({ a: a === 'cyrl' ? 'cyrl' : null }).slice(1)))}
                className={`rounded-md px-3 py-1 font-medium ${alphabet === a ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                {a === 'latn' ? 'Lotin' : 'Кирилл'}
              </button>
            ))}
          </div>
          <a
            href={article ? lexLink(article) : LAW.lex}
            target="_blank"
            rel="noreferrer noopener"
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
          >
            lex.uz ↗
          </a>
        </div>
      </Card>

      {!articles ? (
        <Loading text="Qonun matni yuklanmoqda…" />
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
          {/* Mundarija va qidiruv */}
          <aside className="lg:sticky lg:top-20 lg:self-start">
            <button
              type="button"
              onClick={() => setToc(!toc)}
              className="mb-3 flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm font-semibold lg:hidden"
            >
              Mundarija va qidiruv <Chevron open={toc} />
            </button>
            <div className={`${toc ? 'block' : 'hidden'} rounded-2xl border border-slate-200 bg-white shadow-sm lg:block`}>
              <div className="border-b border-slate-100 p-3">
                <input
                  type="search"
                  value={q}
                  onChange={(e) => setParams(new URLSearchParams(param({ q: e.target.value || null }).slice(1)), { replace: true })}
                  placeholder={alphabet === 'cyrl' ? 'Қидириш: валюта, алкоголь…' : "Qidirish: valyuta, alkogol, jarima…"}
                  className={INPUT}
                />
              </div>
              <div ref={list} className="relative max-h-[calc(100vh-14rem)] overflow-y-auto p-2">
                {q.trim().length >= 2 ? (
                  <Search articles={articles} q={q} link={(n) => goToArticle(n, { q: true })} select={() => setToc(false)} />
                ) : (
                  <nav aria-label="Mundarija">
                    {chapters.map((b) => (
                      <div key={b.no} className="mb-2">
                        <div className="px-2 pt-2 pb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
                          {b.no}-{s.bob} · {b.title}
                        </div>
                        <ul>
                          {b.moddalar.map((m) => (
                            <li key={m.article}>
                              <Link
                                to={goToArticle(m.article)}
                                data-faol={m.article === num || undefined}
                                aria-current={m.article === num ? 'page' : undefined}
                                onClick={() => setToc(false)}
                                className={`flex gap-2 rounded-lg px-2 py-1.5 text-sm ${
                                  m.article === num ? 'bg-brand-bg font-semibold text-brand' : 'text-slate-700 hover:bg-slate-50'
                                }`}
                              >
                                <span className="w-7 shrink-0 text-right font-mono text-xs leading-5 text-slate-400">{m.article}</span>
                                <span className="min-w-0 flex-1">{m.title}</span>
                                {rules.has(m.article) && (
                                  <span
                                    title={`${rules.get(m.article)!.length} ta tizim qoidasi`}
                                    className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand"
                                  />
                                )}
                              </Link>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </nav>
                )}
              </div>
            </div>
          </aside>

          {/* Asosiy qism */}
          <div className="min-w-0">
            {num !== null && !article ? (
              <Card>
                <p className="text-slate-600">{num}-modda topilmadi. Qonunda 1–{articles.length} moddalar bor.</p>
              </Card>
            ) : article ? (
              <ArticleView
                key={`${article.article}-${alphabet}`}
                article={article}
                articles={articles}
                highlighted={highlighted}
                q={q}
                rules={rules.get(article.article) ?? []}
                s={s}
                goToArticle={goToArticle}
              />
            ) : (
              <Overview chapters={chapters} goToArticle={goToArticle} navigate={navigate} />
            )}
          </div>
        </div>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ bosh ko'rinish

function Overview({
  chapters,
  goToArticle,
  navigate,
}: {
  chapters: ReturnType<typeof toChapters>
  goToArticle: (n: number) => string
  navigate: (to: string) => void
}) {
  return (
    <div className="space-y-5">
      <section>
        <h2 className="mb-3 text-sm font-semibold text-slate-600">Boblar</h2>
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {chapters.map((b) => (
            <li key={b.no}>
              <button
                type="button"
                onClick={() => navigate(goToArticle(b.moddalar[0].article))}
                className="flex h-full w-full flex-col gap-1 rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-slate-300 hover:shadow-sm"
              >
                <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{b.no}-bob</span>
                <span className="font-semibold text-slate-900">{b.title}</span>
                <span className="text-xs text-slate-500">
                  {b.moddalar[0].article}–{b.moddalar[b.moddalar.length - 1].article}-moddalar · {b.moddalar.length} ta
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

// ------------------------------------------------------------------ modda

function ArticleView({
  article: m,
  articles,
  highlighted,
  q,
  rules,
  goToArticle,
  s,
}: {
  s: (typeof WORDS)[Alphabet]
  article: Article
  articles: Article[]
  highlighted: number[]
  q: string
  rules: Meta['qoidalar']
  goToArticle: (n: number, o?: { q?: boolean }) => string
}) {
  const [copied, setCopied] = useState(false)
  const first = useRef<HTMLParagraphElement>(null)
  const previous = articles.find((x) => x.article === m.article - 1)
  const next = articles.find((x) => x.article === m.article + 1)

  useEffect(() => {
    if (first.current) first.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    else window.scrollTo({ top: 0 })
  }, [])

  async function copy() {
    const text = `${m.article}-${s.modda}. ${m.title}\n\n${m.paragraphs.join('\n')}\n\n${LAW.title}, ${LAW.number}`
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      /* ruxsat yo'q */
    }
  }

  const firstIndex = highlighted.length ? Math.min(...highlighted) : -1
  return (
    <article className="space-y-5">
      <Card>
        {m.chapter && (
          <div className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
            {m.chapter.no}-{s.bob} · {m.chapter.title}
          </div>
        )}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-xl font-bold sm:text-2xl">
            {m.article}-{s.modda}. {m.title}
          </h1>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={copy}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            >
              {copied ? 'Nusxa olindi ✓' : 'Nusxa olish'}
            </button>
            <a
              href={lexLink(m)}
              target="_blank"
              rel="noreferrer noopener"
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            >
              lex.uz ↗
            </a>
          </div>
        </div>

        {highlighted.length > 0 && (
          <p className="mt-3 rounded-lg bg-sariq-bg px-3 py-2 text-sm text-slate-700">
            Tahlilda iqtibos qilingan xatboshilar sariq rangda ajratilgan.
          </p>
        )}

        <div className="mt-5 space-y-3 font-serif text-[17px] leading-relaxed text-slate-800">
          {m.paragraphs.map((p, i) => {
            const isHl = highlighted.includes(i)
            return (
              <p
                key={i}
                ref={i === firstIndex ? first : undefined}
                className={`${isItem(m.paragraphs, i) ? 'pl-6' : ''} ${
                  isHl ? '-mx-3 rounded-lg border-l-4 border-sariq bg-sariq-bg px-3 py-1' : ''
                }`}
              >
                <Highlight text={p} q={q} />
              </p>
            )
          })}
        </div>

        {m.changes.length > 0 && (
          <details className="mt-6 rounded-lg bg-slate-50 px-4 py-2 text-sm">
            <summary className="cursor-pointer font-medium text-slate-600">Tahrir tarixi · {m.changes.length}</summary>
            <ul className="mt-2 space-y-1 text-slate-600">
              {m.changes.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </details>
        )}
      </Card>

      {rules.length > 0 && (
        <Card>
          <h2 className="mb-1 font-semibold">Bu modda bo'yicha tizim tekshiradigan qoidalar</h2>
          <p className="mb-3 text-sm text-slate-500">Reklama tekshirilganda shu qoidalar ishlaydi va shu moddaga iqtibos beradi.</p>
          <ul className="divide-y divide-slate-100">
            {rules.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <span className="min-w-0 flex-1 text-sm text-slate-800">{r.nomi}</span>
                <span className="font-mono text-xs text-slate-400">{r.id}</span>
                {(r.daraja === 'QIZIL' || r.daraja === 'SARIQ' || r.daraja === 'YASHIL') && (
                  <SeverityBadge severity={r.daraja as Severity} />
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <nav className="grid grid-cols-2 gap-3" aria-label="Moddalar">
        {previous ? (
          <Link to={goToArticle(previous.article, { q: true })} className="rounded-xl border border-slate-200 bg-white p-3 hover:border-slate-300">
            <span className="block text-xs text-slate-500">← {previous.article}-modda</span>
            <span className="line-clamp-1 text-sm font-medium">{previous.title}</span>
          </Link>
        ) : (
          <span />
        )}
        {next && (
          <Link
            to={goToArticle(next.article, { q: true })}
            className="rounded-xl border border-slate-200 bg-white p-3 text-right hover:border-slate-300"
          >
            <span className="block text-xs text-slate-500">{next.article}-modda →</span>
            <span className="line-clamp-1 text-sm font-medium">{next.title}</span>
          </Link>
        )}
      </nav>
    </article>
  )
}

// ------------------------------------------------------------------ qidiruv

function Search({
  articles,
  q,
  link,
  select,
}: {
  articles: Article[]
  q: string
  link: (n: number) => string
  select: () => void
}) {
  const normQ = norm(q.trim())
  const result = articles
    .map((m) => {
      const inTitle = norm(m.title).includes(normQ) || String(m.article) === normQ
      const paragraph = m.paragraphs.find((p) => norm(p).includes(normQ))
      const count = m.paragraphs.reduce((s, p) => s + norm(p).split(normQ).length - 1, 0)
      return { m, inTitle, paragraph, count }
    })
    .filter((x) => x.inTitle || x.count > 0)
    .sort((a, b) => Number(b.inTitle) - Number(a.inTitle) || b.count - a.count)

  if (result.length === 0) return <p className="px-2 py-6 text-center text-sm text-slate-500">«{q}» topilmadi.</p>
  return (
    <div>
      <div className="px-2 pb-2 text-xs text-slate-500">{result.length} ta moddada topildi</div>
      <ul className="space-y-1">
        {result.map(({ m, paragraph, count }) => (
          <li key={m.article}>
            <Link to={link(m.article)} onClick={select} className="block rounded-lg px-2 py-2 hover:bg-slate-50">
              <span className="flex items-baseline gap-2 text-sm font-medium text-slate-800">
                <span className="font-mono text-xs text-slate-400">{m.article}</span>
                <span className="min-w-0 flex-1">
                  <Highlight text={m.title} q={q} />
                </span>
                {count > 0 && <span className="text-xs text-slate-400">{count}×</span>}
              </span>
              {paragraph && (
                <span className="mt-0.5 line-clamp-2 block pl-7 text-xs text-slate-500">
                  <Highlight text={span(paragraph, normQ)} q={q} />
                </span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Uzun xatboshidan topilgan so'z atrofidagi parcha. */
function span(p: string, normQ: string) {
  const i = norm(p).indexOf(normQ)
  if (i < 60) return p
  return '…' + p.slice(i - 50)
}

/** Matnda qidiruv so'zini belgilash (apostrof turlaridan qat'i nazar). */
function Highlight({ text, q }: { text: string; q: string }): ReactNode {
  const normQ = norm(q.trim())
  if (normQ.length < 2) return text
  const normText = norm(text) // uzunligi matn bilan bir xil: faqat harf almashtirildi
  const parts: ReactNode[] = []
  let pos = 0
  for (let i = normText.indexOf(normQ); i !== -1; i = normText.indexOf(normQ, i + normQ.length)) {
    parts.push(text.slice(pos, i), <mark key={i} className="rounded bg-sariq-mark px-0.5 text-inherit">{text.slice(i, i + normQ.length)}</mark>)
    pos = i + normQ.length
  }
  parts.push(text.slice(pos))
  return <>{parts}</>
}
