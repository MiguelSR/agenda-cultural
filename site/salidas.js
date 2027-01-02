// How people who come from a search engine or an assistant leave the generated pages (owner, 2027-01-02).
// Only counts, through GoatCounter: "seo-<kind of page>/<where to>". Nothing about who; see CLAUDE.md.
(function () {
  'use strict'
  var STYLES = /^(metal|punk|post-punk|rock|indie|electronica|folk|hip-hop|jazz|flamenco|pop|reggae-ska|latina|clasica|otros)$/
  var DATES = /^(hoy|este-fin-de-semana|[a-z]+-\d{4})$/
  var FROM = /(^|\.)(google|bing|duckduckgo|ecosia|yahoo|qwant|startpage|yandex|chatgpt|openai|perplexity|copilot|claude|search\.brave)\.|googlequicksearchbox/

  function kind(path) {
    var p = path.replace(/index\.html$/, '').split('/').filter(Boolean)
    if (!p.length) return 'agenda'
    var fixed = { e: 'concierto', festival: 'festival', grupo: 'grupo', org: 'sala-o-promotora', estilo: 'estilo-en-toda-espana', provincias: 'provincias',
                  directorio: 'directorio', acerca: 'acerca' }[p[0]]
    if (fixed) return fixed
    if (p.length === 1) return 'provincia'
    return p[1] === 'salas' || p[1] === 'festivales' ? p[1] : STYLES.test(p[1]) ? 'estilo' : DATES.test(p[1]) ? 'fecha' : 'ciudad'
  }

  function exit(a) {
    if (a.closest('header')) return 'cabecera'
    if (a.closest('footer')) return 'pie'
    if (a.closest('.cal')) return 'calendario'
    if (a.closest('.tix')) return 'entradas'
    if (a.closest('.src')) return 'fuente'
    var u = new URL(a.href, location.href)
    if (u.origin !== location.origin)
      return /(^|\.)t\.me$/.test(u.hostname) ? 'telegram' : u.pathname.indexOf('/maps/') === 0 ? 'como-llegar' : /(^|\.)instagram\.com$/.test(u.hostname) ? 'instagram' : 'otra-web'
    var k = kind(u.pathname), q = u.searchParams
    if (k !== 'agenda') return k
    return q.has('e') ? 'agenda-ese-concierto' : q.has('desde') ? (q.has('prov') ? 'agenda-ese-dia-en-la-provincia' : 'agenda-ese-dia')
      : q.has('prov') ? 'agenda-de-la-provincia' : 'agenda'
  }

  function searched() {
    var q = new URLSearchParams(location.search)
    if (q.has('ref')) return false  // the bot's messages and shared links say so themselves
    if (/chatgpt|openai|perplexity|copilot/.test(q.get('utm_source') || '')) return true
    try { var h = new URL(document.referrer).hostname } catch (e) { return false }
    return FROM.test(h) && !/^mail\./.test(h)
  }

  if (!searched()) return
  var page = 'seo-' + kind(location.pathname) + '/'
  function count(what) {
    // a source of its own: not one more visit from Google nor an "unknown"
    try { window.goatcounter.count({ path: page + what, title: page + what, referrer: 'recuento-de-salidas', event: true }) } catch (e) {}
  }
  function pressed(ev) {
    var a = ev.target.closest && ev.target.closest('a[href]')
    if (!a || ev.type === 'auxclick' && ev.button !== 1 || a.getAttribute('href')[0] === '#') return
    count('1-pulsa-algo')
    count(exit(a))
  }
  document.addEventListener('click', pressed, true)
  document.addEventListener('auxclick', pressed, true)
  function arrived() { count('0-llega') }
  if (document.readyState === 'complete') arrived()
  else window.addEventListener('load', arrived)  // count.js is there by then
})()
