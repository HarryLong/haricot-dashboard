import { keepPreviousData, QueryCache, VueQueryPlugin } from '@tanstack/vue-query'
import { createApp } from 'vue'

import { SessionExpired } from './api'
import App from './App.vue'
import { router } from './router'
import { sessionExpired } from './session'
import './style.css'
import './cheese.css'

createApp(App)
  .use(router)
  .use(VueQueryPlugin, {
    queryClientConfig: {
      queryCache: new QueryCache({
        onError: (error) => {
          if (error instanceof SessionExpired) sessionExpired.value = true
        },
      }),
      defaultOptions: {
        queries: {
          staleTime: 60_000,
          retry: 1,
          // Keep the previous render while a new window loads (no skeleton flash).
          placeholderData: keepPreviousData,
        },
      },
    },
  })
  .mount('#app')
