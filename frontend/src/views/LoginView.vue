<template>
  <div class="login-page">
    <section class="login-left">
      <div class="login-brand"><span class="mark">日</span>日常优选</div>
      <h1>把日常所需，<br />一次备齐</h1>
      <p>挑选家里常用的好物，随时查看订单进度。</p>
      <img class="login-photo" src="/images/home/welcome.webp" alt="窗边木桌上的日用品提篮" />
    </section>
    <section class="login-right">
      <div class="login-form-box">
        <h2>欢迎回来</h2>
        <div class="hint">请输入账号和密码</div>
        <el-form :model="form" label-position="top" @submit.prevent="submit">
          <el-form-item label="账号">
            <el-input v-model="form.loginName" size="large" placeholder="请输入账号" autocomplete="username" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="form.password" size="large" type="password" show-password
                      placeholder="请输入密码" autocomplete="current-password" />
          </el-form-item>
          <el-button native-type="submit" :loading="loading">登录</el-button>
        </el-form>
      </div>
    </section>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api'
import { homeForRole, setAuth } from '../auth'

const router = useRouter()
const loading = ref(false)
const form = reactive({ loginName: '', password: '' })

async function submit() {
  if (loading.value) return
  if (!form.loginName.trim() || !form.password) {
    ElMessage.warning('请输入账号和密码')
    return
  }
  loading.value = true
  try {
    const res = await http.post('/auth/login', { loginName: form.loginName.trim(), password: form.password })
    const data = res.data
    setAuth({ token: data.token, role: data.role, loginName: data.loginName, userId: data.userId, expiresAt: data.expiresAt })
    router.push(homeForRole(data.role))
  } catch { /* 拦截器提示 */ } finally {
    loading.value = false
  }
}
</script>
