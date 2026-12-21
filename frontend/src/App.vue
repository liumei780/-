<template>
  <router-view v-if="$route.meta.plain" />
  <AppLayout v-else>
    <router-view />
  </AppLayout>
</template>

<script setup>
import AppLayout from './components/AppLayout.vue'
</script>
