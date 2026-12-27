# 境内采购现场复核与筛选成本

## 先核对来源

```sh
backend/.venv311/bin/python scripts/next_wave/radar_recheck.py --recheck-first 3
```

仅接受仓库已有的[脱敏公告记录](../r19/radar/fresh.json)前 1 至 5 行。沿用原生采集的域名、正文体积、路径和 robots 检查。读取失败、无法解析和正文变化均转人工。发现新地址时用 `--compare-location 行号 --candidate 公告网址` 指定同一站点允许栏目内的新候选。不会自动跟随地址变化或重绑来源。新地址即使正文相同也需确认。此次回访前三行，三份正文摘要相符，不能据此判断公告仍在有效期内。

## 按同一采集日核对命中与遗漏

```sh
python3 scripts/next_wave/radar_quality.py --day 2026-12-18 --blind /tmp/af-sample.json
python3 scripts/next_wave/radar_quality.py --day 2026-12-18 --labels /tmp/af-sample.json --seconds 90 --hourly-fen 12000 --capture-fen 20
python3 scripts/next_wave/radar_quality.py --replay --seconds 90 --hourly-fen 12000 --capture-fen 20
```

第一条命令打乱当天全部公告，不附原判定、筛选标签或打分。第二条命令在独立复核人逐行填入 verdict 后运行，可选 valid、invalid、uncertain、expired、intent、policy。核对 URL、原文摘要和北京时间采集日，禁止缺行、重复、换日和空标签。复核人仍须核实网页是否为当时版本。第三条命令复用已有判定，无需真人或联网。

## 已有样本复算

以[历史 303 条](../r18/radar/public.json)加 48 条为输入。351 条已按 URL 和正文摘要分别检查重复。293 条有明确有效或无效判定，其余 58 条单列。下表按每条入选复核 90 秒、每小时 120 元、每条采集 0.20 元假设。入选但尚无明确判定的也计筛选时间。分母为零时不报告比率或单位成本。

|方法|入选|有效|误报|漏报|复核分钟|估算每条有效成本（元）|
|---|---:|---:|---:|---:|---:|---:|
|首筛|31|23|2|2|46.5|7.10|
|补查|34|25|3|0|51|6.89|
|优先队列|31|25|0|0|46.5|6.53|

误报率按误报除以全部已判无效数，入选错误占比按误报除以已明确判定的入选数，漏报率按漏报除以全部已判有效数。有效仅指符合历史筛选标准。优先队列使用同一批次的历史二次判定，无法推断新样本泛化、全国覆盖率、有效商机金额或实际销售收益。渠道成本以域名分组，未分摊多渠道共用投入。
