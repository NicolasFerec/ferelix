<script setup lang="ts">
import {h, onBeforeUnmount, onMounted, onUpdated, ref, render, useAttrs} from "vue";
import type {BufferedVideo} from "@/services/playbackBuffer";

defineOptions({inheritAttrs:false});
const props=defineProps<{prepared?: BufferedVideo}>();
const emit=defineEmits<{element:[video:HTMLVideoElement]}>();
const wrapper=ref<HTMLElement>();
const attrs=useAttrs();
// Patch the existing vnode so the browser keeps its decoder and MediaSource.
const host=props.prepared?.host ?? document.createElement("div");
function update(){
  const bindings={...attrs};
  if(!bindings.src) delete bindings.src;
  render(h("video", bindings),host);
}
onMounted(()=>{
  host.style.display="contents";
  wrapper.value?.appendChild(host);
  update();
  emit("element",host.firstElementChild as HTMLVideoElement);
});
onUpdated(update);
onBeforeUnmount(()=>render(null,host));
</script>
<template><div ref="wrapper" class="contents"></div></template>
