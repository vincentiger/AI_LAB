<script setup>
import { computed, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const props = defineProps({
  search: { type: String, default: '' },
  items: { type: Array, default: () => [] } // tree: [{title, refno, children:[{title,url}]}]
})

const router = useRouter()
const route = useRoute()

function resolveRoute(node) {
  // ✅ 你的 children.url = route name
  const routeName = node?.url ? String(node.url).trim() : null
  const path = node?.path ? String(node.path).trim() : null
  return { routeName, path }
}

const groups = computed(() => {
  const rawGroups = Array.isArray(props.items) ? props.items : []

  return rawGroups.map((g, gi) => {
    const title = String(g.title || `Group ${gi + 1}`)
    const key = String(g.refno || g.code || g.id || title)

    const children = Array.isArray(g.children) ? g.children : []
    const items = children.map((c, ci) => {
      const r = resolveRoute(c)
      return {
        key: String(c.refno || c.code || c.id || c.title || `${key}-${ci}`),
        label: String(c.title || '未命名'),
        desc: String(c.desc || c.description || ''),
        icon: c.icon || null,
        badge: c.badge || '',
        routeName: r.routeName, // ✅ 用 url 當 route name
        path: r.path,
        _raw: c
      }
    })

    return { key, title, items }
  })
})

const filteredGroups = computed(() => {
  const q = String(props.search || '').trim().toLowerCase()
  if (!q) return groups.value

  const keepItem = (it) => {
    const hay = [it.label, it.desc, it.routeName, it.path].filter(Boolean).join(' ').toLowerCase()
    return hay.includes(q)
  }

  return groups.value
    .map(g => ({ ...g, items: g.items.filter(keepItem) }))
    .filter(g => g.items.length > 0 || g.title.toLowerCase().includes(q))
})

const collapsed = reactive({})
function toggleGroup(key) {
  collapsed[key] = !collapsed[key]
}

function isActive(item) {
  if (item.routeName && route.name) return String(route.name) === String(item.routeName)
  if (item.path && route.path) return String(route.path) === String(item.path)
  return false
}

function go(to) {
  router.push(to)
}

function onItemClick(item) {
  if (item.routeName) {
    router.push({ name: item.routeName })
    return
  }
  if (item.path) {
    router.push(item.path)
    return
  }
  console.warn('[Sidebar] menu item has no route:', item._raw)
}
</script>
