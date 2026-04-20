//C:\ai_erp\frontend\src\router\index.js
import { createRouter, createWebHashHistory } from 'vue-router'
const LoginView = () => import('@/views/loginView.vue')
const MainDashboard = () => import('@/views/MainDashboard.vue')
const CustomerCreate = () => import('@/views/CustomerCreate.vue')
const LabMech = () => import('@/views/labMech.vue')

const routes = [
  // ✅ 進站先導到 login
  { path: '/', redirect: '/login' },

  { path: '/login', component: LoginView, meta: { title: '登入' } },
  { path: '/dashboard', component: MainDashboard, meta: { title: '主控台' } },

  {
    path: '/customer_create',
    name: 'customer_create',
    component: CustomerCreate,
    meta: { title: '客戶新增 / 編輯' },
  },
  {
    path: '/customer_edit/:custno',
    redirect: (to) => ({
      name: 'customer_create',
      query: { refno: to.params.custno },
    }),
  },
  {
    path: '/customer_view',
    name: 'customer_view',
    component: () => import('@/views/customer_view.vue'),
    meta: { title: '客戶查詢' },
  },

  {
    path: '/order_view',
    name: 'order_view',
    component: () => import('@/views/order_view.vue'),
    meta: { title: '訂單查詢' },
  },

  {
    path: '/ai_alerts',
    name: 'ai_alerts',
    component: () => import('@/views/AiAlertsTable.vue'),
    meta: { title: '出貨明細' },
  },

  // ✅ 應收帳款套用（只留一個）
  {
    path: '/ar_apply',
    name: 'ar_apply',
    component: () => import('@/views/ArApplyView.vue'),
    meta: { title: '應收帳款沖帳' },
  },

  {
    path: '/ar_manage',
    name: 'ar_manage',
    component: () => import('@/views/ar_manage.vue'),
    meta: { title: '應收帳款維護' },
  },

  {
    path: '/rpt_sales_perf',
    name: 'rpt_sales_perf',
    component: () => import('@/views/rpt_sales_perf.vue'),
    meta: { title: '業務績效儀表板' },
  },
  {
    path: '/rpt_fulfill',
    name: 'rpt_fulfill',
    component: () => import('@/views/rpt_fulfill.vue'),
    meta: { title: '出貨達成率' },
  },
  {
    path: '/ai_todo',
    name: 'ai_todo',
    component: () => import('@/views/ai_todo.vue'),
    meta: { title: 'AI 今日優先處理訂單' },
  },
  {
    path: '/inv_grn_view',
    name: 'inv_grn_view',
    component: () => import('@/views/InvGrnView.vue'),
  },
  {
    path: '/lab',
    name: 'lab',
    component: () => import('@/views/lab.vue'),
  },
  {
    path: '/lab/qet',
    name: 'lab_qet',
    component: () => import('@/views/inspectValues.vue')
  },
  {
    path: '/lab/mech',
    name: 'lab_mech',
    component: LabMech,
    meta: { title: '機械性質試驗紀錄表' },
  },
  // ✅ 一定要最後：未知路由導回 /login（避免子路徑下白頁/錯頁）
  { path: '/:pathMatch(.*)*', redirect: '/login' },
]


const BASE = import.meta.env.BASE_URL || '/'

const router = createRouter({
  history: createWebHashHistory(import.meta.env.BASE_URL || '/ai/'), // 2. 套用 Hash
  routes,
})

router.afterEach((to) => {
  const base = 'Synaptic ERP'
  const t = to.meta?.title
  document.title = t ? `${t} - ${base}` : base
})

export default router