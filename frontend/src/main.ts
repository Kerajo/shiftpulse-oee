import { createApp } from 'vue'
import { autoAnimatePlugin } from '@formkit/auto-animate/vue'
import App from './App.vue'
import { readFastMotion } from './motion'
import './style.css'

createApp(App)
  .use(autoAnimatePlugin, {
    ...readFastMotion(),
    // Superseded causes and evidence should disappear as soon as the new record arrives.
    animations: { remove: false },
  })
  .mount('#app')
