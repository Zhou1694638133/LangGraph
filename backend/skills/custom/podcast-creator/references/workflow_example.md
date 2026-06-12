# 瀹屾暣娴佺▼绀轰緥

## 绀轰緥涓€锛氬浜哄璇濇挱瀹?

```
鐢ㄦ埛锛氱敓鎴愪竴涓?鍒嗛挓鐨凙I涓婚鎾锛屼富鎸佷汉鍜屽槈瀹惧璇?

Agent 绗?姝?- 鑴氭湰鍒涗綔锛?
鐢熸垚瀹屾暣瀵硅瘽鑴氭湰锛堜富鎸佷汉 + 鍢夊锛岀害1200瀛楋級
鈫?杈撳嚭鑴氭湰锛岃闂細"鑴氭湰鏄惁婊℃剰锛?
鈫?绛夊緟鐢ㄦ埛纭

鐢ㄦ埛锛氬彲浠ワ紝灏辫繖涓?

Agent 绗?姝?- 闊宠壊璁捐锛?
璋冪敤 doubao_voice_design(voice_description="娓╂煍鐭ユ€х殑濂充富鎸佷汉", text="澶у濂斤紝娆㈣繋鏉ュ埌浠婂ぉ鐨勮妭鐩?)
鈫?鑾峰緱 audio_url_host锛堜富鎸佷汉闊宠壊鏍锋湰锛?
璋冪敤 doubao_voice_design(voice_description="娌夌ǔ鐫挎櫤鐨勭敺鍢夊", text="寰堥珮鍏磋兘鏉ュ埌杩欓噷")
鈫?鑾峰緱 audio_url_guest锛堝槈瀹鹃煶鑹叉牱鏈級
鈫?灞曠ず涓や釜闊宠壊鏍锋湰锛岃闂細"璇疯瘯鍚煶鑹叉牱鏈紝鏄惁婊℃剰锛?

鐢ㄦ埛锛氫富鎸佷汉闊宠壊鍙互锛屽槈瀹惧０闊冲啀娌夌ǔ涓€鐐?

Agent锛氶噸鏂拌皟鐢?doubao_voice_design 璋冩暣鍢夊闊宠壊鎻忚堪锛岀敓鎴愭柊鏍锋湰
鈫?鍐嶆璇㈤棶纭

鐢ㄦ埛锛氬ソ鐨勶紝鍙互浜?

Agent 绗?姝?- 鎵归噺鍚堟垚锛?
涓绘寔浜烘墍鏈夊璇?鈫?閫愬彞璋冪敤 doubao_voice_synthesis(reference_audio=audio_url_host, text=姣忓彞璇?
鍢夊鎵€鏈夊璇?鈫?閫愬彞璋冪敤 doubao_voice_synthesis(reference_audio=audio_url_guest, text=姣忓彞璇?

Agent 绗?姝?- BGM閫夋嫨锛?
璋冪敤 select_background_music(scene_description="绉戞妧鎰熴€佽交鏉剧殑鎾鑳屾櫙闊充箰")

Agent 绗?姝?- 闊抽鎷兼帴锛?
璋冪敤 concatenate_audio(audio_paths=[...鎵€鏈夌墖娈佃矾寰?..], crossfade_duration=200, silence_duration=1200)

Agent 绗?姝?- 娣烽煶杈撳嚭锛?
璋冪敤 mix_audio_with_bgm(voice_audio=鎷兼帴鍚庤矾寰? bgm_audio=BGM璺緞, bgm_volume=-26, intro_duration=4, normalize=True)
鈫?瀹屾垚锛佽緭鍑烘渶缁堥煶棰戞枃浠?
```

---

## 绀轰緥浜岋細鐙櫧鎾

```
鐢ㄦ埛锛氬府鎴戝仛涓€涓?鍒嗛挓鐨勪骇鍝佷粙缁嶇嫭鐧介煶棰戯紝鏅€氳瘽濂冲０锛屽亸鍟嗗姟椋?

Agent 绗?姝?- 鑴氭湰鍒涗綔锛?
鐢熸垚鐙櫧鑴氭湰锛堢害700瀛楋紝鍟嗗姟浠嬬粛椋庢牸锛?
鈫?杈撳嚭鑴氭湰锛岀瓑寰呯‘璁?

鐢ㄦ埛锛氳剼鏈琌K锛岀◢寰姞涓€鐐逛翰鍒囨劅

Agent锛氳皟鏁磋剼鏈姘?
鈫?鍐嶆杈撳嚭淇敼鐗堣剼鏈?

鐢ㄦ埛锛氬彲浠ヤ簡

Agent 绗?姝?- 闊宠壊璁捐锛?
璋冪敤 doubao_voice_design(voice_description="鏍囧噯鏅€氳瘽锛屽晢鍔′翰鍒囩殑濂冲０", text="澶у濂斤紝浠婂ぉ寰堥珮鍏村拰澶у浠嬬粛...")
鈫?鐢熸垚闊宠壊鏍锋湰锛岃闂‘璁?

鐢ㄦ埛锛氬ソ鐨勶紝灏辫繖涓?

Agent 绗?姝?- 鎵归噺鍚堟垚锛?
鎸夋钀介€愭璋冪敤 doubao_voice_synthesis(reference_audio=audio_url, text=姣忔鏂囨湰)

Agent 绗?姝?- BGM锛堝彲璇㈤棶鐢ㄦ埛锛夛細
"鏄惁闇€瑕佹坊鍔犺儗鏅煶涔愶紵"

鐢ㄦ埛锛氫笉闇€瑕佷簡

Agent 绗?姝?- 闊抽鎷兼帴锛?
璋冪敤 concatenate_audio锛堜粎浜哄０鐗囨锛宻ilence_duration=800ms锛?
鈫?瀹屾垚锛佽緭鍑烘渶缁堥煶棰?
```

---

## 绀轰緥涓夛細鐢ㄦ埛鎻愪緵鍙傝€冮煶棰戯紙澹伴煶鍏嬮殕锛?

```
鐢ㄦ埛锛氭垜涓婁紶浜嗕竴娈垫垜鑷繁鐨勫０闊筹紝甯垜鐢ㄨ繖涓０闊崇敓鎴愪竴娈佃闊虫暀绋?

Agent 绗?姝?- 闊宠壊鏉ユ簮锛?
妫€娴嬪埌鐢ㄦ埛涓婁紶浜嗗弬鑰冮煶棰?鈫?浣跨敤 doubao_voice_synthesis 鍏嬮殕
璋冪敤 doubao_voice_synthesis(reference_audio=鐢ㄦ埛涓婁紶璺緞, text="娴嬭瘯涓€涓嬶紝杩欐槸鍏嬮殕鐨勫０闊虫晥鏋?)
鈫?鐢熸垚鍏嬮殕鏍锋湰锛岃闂細"鍏嬮殕鏁堟灉鏄惁绗﹀悎鎮ㄧ殑棰勬湡锛?

鐢ㄦ埛锛氬緢鎺ヨ繎锛岀户缁?

锛堝悗缁楠ゅ悓鐙櫧鎾娴佺▼锛?
```

