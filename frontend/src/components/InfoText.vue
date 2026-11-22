<script setup lang="ts">
import type { Info } from '../metricInfo'

defineProps<{ info: Info }>()
</script>

<template>
  <p v-for="(t, i) in info.text" :key="i">{{ t }}</p>
  <table v-if="info.scale">
    <tbody>
      <tr v-for="[range, meaning] in info.scale" :key="range">
        <td>{{ range }}</td>
        <td>{{ meaning }}</td>
      </tr>
    </tbody>
  </table>
</template>
