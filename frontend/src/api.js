import axios from 'axios'
import { ElMessage } from 'element-plus'
import { auth, clearAuth } from './auth'

const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || '/api/v1',
  timeout: 60000
})

http.interceptors.request.use((config) => {
  if (auth.token) {
    config.headers.Authorization = `Bearer ${auth.token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const body = error.response?.data || {}
    const code = body.code || 'NETWORK_ERROR'
    const tips = {
      CART_QTY_LIMIT: '数量超出上限，请减少购买数量',
      STOCK_SHORTAGE: '库存不足，请调整数量',
      VERSION_CONFLICT: '商品信息已变化，请刷新后重试',
      PRODUCT_INACTIVE: '该商品已下架，请重新选择',
      IDEMPOTENCY_CONFLICT: '本次操作与上次不同，请刷新后重试'
    }
    const message = tips[code] || ({
      400: '请检查填写的内容', 401: '账号或密码有误', 403: '暂无权限进行此操作',
      404: '未找到相关记录', 409: '信息已变化，请刷新后查看'
    }[status] || (status ? '暂时无法完成操作，请稍后重试' : '网络连接失败，请检查网络后重试'))
    if (status === 401) {
      clearAuth()
      if (window.location.pathname.startsWith('/login')) {
        ElMessage.error(message)
      } else {
        ElMessage.warning('登录已失效，请重新登录')
        window.location.href = '/login'
      }
    } else if (status !== 409 || error.config?.skip409 !== true) {
      ElMessage.error(message)
    }
    const wrapped = new Error(message)
    wrapped.code = code
    wrapped.status = status
    wrapped.data = body.data
    wrapped.requestId = body.requestId
    return Promise.reject(wrapped)
  }
)

export default http
