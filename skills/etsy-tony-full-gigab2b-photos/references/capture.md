# 保存当前镜头，防止重复发起

只在需要本地实图来验收或交付成套文件时使用。只需要聊天展示时遵守宿主的原生交付规则，不制作额外副本。不要把图像编码、完整工具结果或逐块写文件的命令送入对话。不要到另一个运行环境里寻找上一次调用的内存变量。

## 有原始文件

优先使用生成工具提供的可访问原始文件。核对它来自本次生成，再将完整字节写到本轮 `target`，不改尺寸、不转码、不覆盖已有文件。运行 `python Q RUN receive` 并确认 `review`，随后执行视觉验收。若只有用户补发的图片，须确认商品、镜头及版本。截图和参考图不能作为成品。

## 仅返回图像数据

若宿主支持在一次调用内处理返回值，直接在该次调用里将结果交给当前任务。填写真实的相对路径和已核验的图片请求参数。限定在用户工作目录内，用本轮 `start` 返回的 `transfer`，不要自造文件名。一次只调用一个镜头，禁止把结果打印出来再复制。以下示例适用于同时提供内置图片工具、文件补丁和原生展示接口的环境。

```js
// @exec: {"yield_time_ms": 120000}
const receipt = "etsy-output/<实际任务目录>/<本轮 transfer>";
const args = {prompt: "<当前镜头完整提示词>", referenced_image_paths: ["<已查看的原图绝对路径>"], transparent_background: false};
if (!/^[^\r\n<>]+\/work\/shot-[0-9]+-[a-f0-9]{10}\.png\.b64$/.test(receipt) ||
    /(^|[\\/])\.\.([\\/]|$)|^([\\/]|[a-z]:)/i.test(receipt)) throw Error("Check the job directory");
const result = await tools.image_gen__imagegen(args);
let received = false;
try {
  const url = result.image_url;
  if (/^data:(?:image\/(?:png|jpeg|webp)|application\/octet-stream);base64,[A-Za-z0-9+/]+={0,2}$/.test(url)) {
    await tools.apply_patch("*** Begin Patch\n*** Add File: " + receipt + "\n+" + url + "\n*** End Patch");
    received = true;
  }
} catch {
  // Never print a transfer exception that may contain the returned image.
} finally {
  generatedImage(result);
}
text(received ? "Check the transfer with receive" : "Keep this attempt and locate its original file");
```

紧接着运行 `python Q RUN receive`。文件校验成功后将返回 `review`，传递用的文件会被清理。核对已展示的原图和本地文件来自同一镜头。画面已清晰可查时不要重复回传整幅图。需要放大核对时只看相关细节，保留原始文件。确认通过后才能执行 pass。

## 中断或异常

- 重新进入任务时先查 status。动作是 `receive` 时，执行 receive 或 start 都会优先恢复文件，不发新请求。动作是 `review` 时先复核。
- 如果写入中断、结果无法访问或格式校验失败，保留在途状态，不要自动重发。已经看见图片不能认定为无输出。找不到原文件时只请用户补发对应原图，或经明确同意后重做该张。
- 旧客户端没有这个交接方式时，优先按它支持的本地文件方式验收。不要要求用户授予常驻权限。平台对话上限仍可能触发，换聊天后用同一编号和原目录继续。
