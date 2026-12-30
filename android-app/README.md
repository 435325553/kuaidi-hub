# 快递管家 Android 客户端（WebView 壳）

原生 WebView 壳，加载你部署的快递管家网页端，**纯 Java、零第三方依赖**。

## 构建

需要 JDK 17、Android SDK（compileSdk 33）与 Gradle 7.5+：

```bash
cd android-app
gradle assembleRelease
# 产物：app/build/outputs/apk/release/app-release.apk
```

- SDK 路径写在 `local.properties`：`sdk.dir=<ANDROID_SDK>`
- 工具链：AGP 7.4.2 / Gradle 7.5 / JDK 17 / compileSdk 33 / minSdk 24 / targetSdk 33
- 签名：仓库不包含 keystore。需要签名包时设置环境变量后构建：
  `KUAIDI_KEYSTORE`（keystore 路径）、`KUAIDI_KEYSTORE_PASSWORD`、`KUAIDI_KEY_ALIAS`、`KUAIDI_KEY_PASSWORD`
- 安装到真机：`adb -s <serial> install -r app/build/outputs/apk/release/app-release.apk`

## 服务器地址

`MainActivity.java` 中 `DEFAULT_URL` 默认是占位地址 `http://192.168.1.100:8099`，请改成你的服务地址；
App 启动时若连不上会进入错误页，也可以直接在错误页里修改并保存（SharedPreferences `kuaidi_hub/server_url`）。

## 壳层能力（`app/src/main/java/com/kuaidi/hub/MainActivity.java`）

| 能力 | 说明 |
|---|---|
| 启动探测 | 启动先原生 GET `/health`（2.5s 超时），可达才交给 WebView；不可达显示错误页，可改服务器地址并保存 |
| blob 导出 | 注入脚本 hook `URL.createObjectURL` + `HTMLAnchorElement.prototype.click`，把导出 xlsx 存到 `下载/快递管家/` |
| 剪贴板 | HTTP 下 `navigator.clipboard` 不可用，注入 polyfill 走原生 `ClipboardManager` |
| 弹窗 | `alert` / `confirm` / `prompt` 用原生 AlertDialog 实现 |
| 文件选择 | `onShowFileChooser` + `startActivityForResult` |
| 返回键 | WebView 可后退则后退，否则双击退出 |
| 明文 HTTP | `usesCleartextTraffic="true"`（内网地址） |

## 注意

- 手机需与服务在同一局域网；换了地址在错误页里改即可。
- 改网页端（`frontend/`）不需要重新打 APK，壳加载的是网页。
- 改壳代码后要递增 `app/build.gradle` 的 `versionCode` / `versionName`。
