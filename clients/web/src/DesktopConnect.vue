<script setup lang="ts">
import { onMounted,ref } from "vue";
import {useI18n} from "vue-i18n";
import {desktop} from "./services/desktop";
import {broadcastQuestion,question,readAnnouncement,readBroadcast} from "./services/lanDiscovery";
import {origin} from "./services/serverAddress";

const {t}=useI18n()
const input=ref(""), servers=ref<string[]>([]),busy=ref(false),error=ref(false),searching=ref(false)
async function scan(){
 searching.value=true
 const {nonce,packet}=broadcastQuestion()
 const id=crypto.getRandomValues(new Uint16Array(1))[0]
 try{
 const responses=await desktop.discover(packet,question(id))
 servers.value=[...new Set(responses.flatMap(({bytes,address})=>{
 const sender=new Uint8Array(address.split(".").map(Number))
 return [...readBroadcast(bytes,nonce,sender),...readAnnouncement(bytes,id,sender)].map(s=>s.url)
 }))]
 }finally{searching.value=false}
}
async function connect(){
 busy.value=true
 try{await desktop.connect(origin(input.value));location.replace("/")}
 catch{error.value=true;busy.value=false}
}
onMounted(scan)
</script>
<template>
<main class="min-h-screen grid place-items-center bg-background p-6">
<form class="surface-panel w-full max-w-lg p-8 grid gap-5" @submit.prevent="connect">
<img width="48" :src="'/assets/brand/ferelix-icon.svg'" alt="Ferelix">
<h1 class="page-heading">{{t('desktop.title')}}</h1>
<button type="button" class="button-secondary" v-for="url in servers" :key="url" @click="input=url">{{url}}</button>
<button type="button" class="button-secondary" :disabled="searching" @click="scan">{{t(searching?'desktop.searching':'desktop.scan')}}</button>
<label class="grid gap-2">{{t('desktop.address')}}<input v-model="input" class="rounded-lg border border-border p-3" required placeholder="https://ferelix.example.com"></label>
<p v-if="error" class="form-error" role="alert">{{t('desktop.failed')}}</p>
<button type="submit" class="button-primary" :disabled="busy">{{t('desktop.connect')}}</button>
</form>
</main>
</template>
