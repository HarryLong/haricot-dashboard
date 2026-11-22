<script setup lang="ts">
import { sessionExpired } from './session'

const reload = () => window.location.reload()
</script>

<template>
  <header class="topbar">
    <div class="page topbar-inner">
      <strong class="brand">Glucose</strong>
      <nav>
        <RouterLink to="/">Overview</RouterLink>
        <RouterLink to="/insulin">Insulin</RouterLink>
      </nav>
    </div>
  </header>

  <div v-if="sessionExpired" class="page">
    <div class="card session" role="alert">
      Your login session has expired.
      <button type="button" class="link" @click="reload">Reload to log in again</button>
    </div>
  </div>

  <main class="page">
    <RouterView />
  </main>
</template>

<style scoped>
.topbar {
  border-bottom: 1px solid var(--hairline);
  background: var(--surface);
  margin-bottom: 16px;
}
.topbar-inner {
  display: flex;
  align-items: center;
  gap: 24px;
  padding-top: 10px;
  padding-bottom: 10px;
}
.brand {
  font-size: 1.05rem;
}
nav {
  display: flex;
  gap: 16px;
}
nav a {
  color: var(--ink-2);
  text-decoration: none;
  padding: 4px 0;
  border-bottom: 2px solid transparent;
}
nav a.router-link-exact-active {
  color: var(--ink);
  border-bottom-color: currentColor;
}
.session {
  margin-bottom: 16px;
  display: flex;
  gap: 12px;
  align-items: center;
}
</style>
