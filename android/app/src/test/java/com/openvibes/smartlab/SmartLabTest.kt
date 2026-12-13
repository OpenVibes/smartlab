package com.openvibes.smartlab

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SmartLabTest {

    // ------------------------------------------------------------------ JSON parsing (samples from demo server)

    @Test
    fun parseRunDetailFromDemoSample() {
        val sample = """
        {
          "run": {
            "id": 3,
            "number": 3,
            "title": "randaugment m=15",
            "project": {"id": 2, "slug": "vision-baselines", "name": "Vision baselines"},
            "notebook": {"id": 3, "name": "augmentation-sweep", "rev": 1},
            "runtime": {"id": 1, "name": "Workstation", "kind": "machine"},
            "mode": "batch",
            "status": "failed",
            "error": "Cell 3 raised an error.",
            "params": {"aug": "randaugment", "lr": 0.003, "epochs": 30},
            "options": {},
            "summary": {"loss": 0.4504, "val_loss": 0.5598, "val_acc": 0.7922, "lr": 8.217e-06},
            "progress": {"cell": 5, "cells": 5},
            "external": {"kernel": "user/nb", "url": "https://www.kaggle.com/code/user/nb", "version": "1"},
            "notes": "- check lr",
            "tags": ["sweep"],
            "starred": true,
            "created_by": "demo",
            "created_at": "2026-12-13T09:25:47Z",
            "started_at": "2026-12-13T09:26:27Z",
            "finished_at": "2026-12-13T09:32:27Z",
            "duration_s": 360.0,
            "folder": "projects/vision-baselines/runs/0003-augmentation-sweep-workstation",
            "artifacts": [
              {"id": 9, "path": "predictions.csv", "size": 5115, "mime": "text/csv", "updated_at": "2026-12-13T18:26:27Z", "model_version_id": null, "file": "outputs/predictions.csv"},
              {"id": 10, "path": "boundary.png", "size": 24100, "mime": "image/png", "updated_at": "2026-12-13T18:26:27Z", "model_version_id": null, "file": "outputs/boundary.png"}
            ],
            "metric_keys": ["loss", "val_loss", "val_acc", "lr"],
            "logged_params": {"aug": "randaugment", "epochs": 30, "optimizer": "adamw", "seed": 3},
            "models": [{"name": "resnet18-cifar10", "version": 3, "id": 3, "model_id": 1}]
          }
        }
        """.trimIndent()

        val r = Parse.run(JSONObject(sample).getJSONObject("run"))
        assertEquals(3L, r.id)
        assertEquals(3, r.number)
        assertEquals("randaugment m=15", r.title)
        assertEquals("vision-baselines", r.project.slug)
        assertEquals("augmentation-sweep", r.notebook?.name)
        assertEquals("Workstation", r.runtime?.name)
        assertEquals("machine", r.runtime?.kind)
        assertEquals("failed", r.status)
        assertEquals("Cell 3 raised an error.", r.error)
        assertEquals(360.0, r.durationS!!, 1e-6)
        assertTrue(r.starred)
        assertEquals("https://www.kaggle.com/code/user/nb", r.external?.url)
        assertEquals(2, r.artifacts.size)
        assertTrue(r.artifacts[0].isText)
        assertTrue(r.artifacts[1].isImage)
        assertEquals(4, r.metricKeys.size)
        assertEquals("adamw", r.loggedParams["optimizer"])
        assertEquals(1, r.models.size)
        assertEquals("resnet18-cifar10", r.models[0].name)
    }

    @Test
    fun parseExecsFromDemoSample() {
        val sample = """
        {
          "execs": [
            {
              "id": "r6-c0",
              "cell_id": "fe441f7d",
              "index": 0,
              "code": "arch = \"resnet18\"\nlr = 1e-3",
              "outputs": [
                {"output_type": "stream", "name": "stdout", "text": "Python 3.12.3\ntorch 2.7.0\n"},
                {"output_type": "display_data", "data": {"image/png": "iVBORw0KGgo=", "text/plain": "<Figure>"}},
                {"output_type": "error", "ename": "RuntimeError", "evalue": "CUDA OOM", "traceback": ["\u001b[31mRuntimeError\u001b[0m: CUDA OOM"]}
              ],
              "status": "error",
              "count": 1,
              "started_at": "2026-12-13T18:02:27Z",
              "finished_at": "2026-12-13T18:02:29Z",
              "seconds": 2.0
            }
          ]
        }
        """.trimIndent()

        val execs = Parse.execs(JSONObject(sample))
        assertEquals(1, execs.size)
        val e = execs[0]
        assertEquals("r6-c0", e.id)
        assertEquals("fe441f7d", e.cellId)
        assertEquals("error", e.status)
        assertEquals(3, e.outputs.size)
        assertTrue(e.outputs[0] is NbOutput.Stream)
        val disp = e.outputs[1] as NbOutput.Display
        assertEquals("iVBORw0KGgo=", disp.data["image/png"])
        val err = e.outputs[2] as NbOutput.Error
        assertEquals("RuntimeError", err.ename)
        assertEquals(1, err.traceback.size)
    }

    @Test
    fun parseRuntimesFromDemoSample() {
        val sample = """
        {
          "runtimes": [
            {
              "id": 1, "slug": "workstation", "name": "Workstation", "kind": "machine",
              "state": "busy", "online": true, "interactive": true, "enabled": true,
              "config": {"description": "RTX 4090"},
              "info": {
                "hostname": "workstation", "python": "3.12.3", "cuda": "12.8",
                "gpus": [{"name": "NVIDIA GeForce RTX 4090", "mem_mb": 24564}],
                "cpu": 32, "ram_gb": 64,
                "packages": {"torch": "2.7.0", "numpy": "2.2.1"}
              },
              "stats": {
                "gpu_util": 71.8, "gpu_mem_used": 14378.8, "gpu_mem_total": 24564,
                "gpu_temp": 64, "cpu": 23.0, "ram_used": 21.4, "ram_total": 62.7
              },
              "last_seen": "2026-12-13T18:26:27Z", "sessions": 0, "active_runs": 1
            },
            {
              "id": 4, "slug": "kaggle", "name": "Kaggle", "kind": "kaggle",
              "state": "ready", "online": true, "interactive": false, "enabled": true,
              "config": {"token": null, "accelerator": "gpu-t4", "internet": true, "token_hint": "…oken"},
              "info": {}, "stats": {}, "last_seen": null, "sessions": 0, "active_runs": 0
            }
          ],
          "accelerators": ["cpu", "gpu-t4", "tpu-v5e"],
          "server": "http://127.0.0.1:8903"
        }
        """.trimIndent()

        val resp = Parse.runtimesResp(JSONObject(sample))
        assertEquals(2, resp.runtimes.size)
        val ws = resp.runtimes[0]
        assertEquals("Workstation", ws.name)
        assertNull(ws.offlineReason)
        assertEquals("12.8", ws.info.cuda)
        assertEquals("2.7.0", ws.info.packages["torch"])
        assertEquals(24564, ws.info.gpus[0].memMb)
        assertEquals(71.8, ws.stats.gpuUtil!!, 0.01)
        assertEquals(1, ws.activeRuns)

        val kg = resp.runtimes[1]
        assertEquals("kaggle", kg.kind)
        assertEquals("gpu-t4", kg.configAccelerator)
        assertTrue(kg.configInternet)
        assertEquals(listOf("cpu", "gpu-t4", "tpu-v5e"), resp.accelerators)
    }

    @Test
    fun parseModelsFromDemoSample() {
        val sample = """
        {
          "model": {
            "id": 1, "name": "resnet18-cifar10", "description": "",
            "project": {"id": 2, "slug": "vision-baselines", "name": "Vision baselines"},
            "versions": 3, "size": 547105, "updated_at": "2026-12-13T18:26:27Z",
            "latest": {
              "id": 3, "version": 3, "run_id": 4,
              "run": {"number": 4, "runtime": "Workstation", "kind": "machine"},
              "size": 184035,
              "files": [{"path": "config.json", "size": 35}, {"path": "model.pt", "size": 184000}],
              "metrics": {"val_acc": 0.9336, "val_loss": 0.3811},
              "framework": "torch", "note": "trivialaugment run", "stage": "best",
              "created_at": "2026-12-13T18:26:27Z", "folder": "models/resnet18-cifar10/v3"
            },
            "all_versions": [
              {
                "id": 3, "version": 3, "run_id": 4,
                "run": {"number": 4, "runtime": "Workstation", "kind": "machine"},
                "size": 184035, "files": [{"path": "model.pt", "size": 184000}],
                "metrics": {"val_acc": 0.9336}, "framework": "torch", "note": "", "stage": "best",
                "created_at": "2026-12-13T18:26:27Z", "folder": "models/resnet18-cifar10/v3"
              }
            ]
          }
        }
        """.trimIndent()

        val m = Parse.model(JSONObject(sample).getJSONObject("model"))
        assertEquals("resnet18-cifar10", m.name)
        assertEquals("Vision baselines", m.project?.name)
        assertEquals(3, m.versions)
        assertEquals("best", m.latest?.stage)
        assertEquals(2, m.latest?.files?.size)
        assertEquals(1, m.allVersions.size)
        assertEquals(4L, m.allVersions[0].runId)
    }

    @Test
    fun parseStreamEventsAndSseFrames() {
        val sse = SseParser()
        assertNull(sse.line(": ping"))
        assertNull(sse.line(""))
        assertNull(sse.line("""data: {"type":"stats","runtime":1,"stats":{"gpu_util":82.5}}"""))
        val frame = sse.line("")
        assertNotNull(frame)
        val ev = Parse.streamEvent(frame!!.second) as StreamEvent.StatsUpdated
        assertEquals(1L, ev.runtimeId)
        assertEquals(82.5, ev.stats.gpuUtil!!, 1e-6)

        val metricsEv = Parse.streamEvent("""{"type":"metrics","run":6,"rows":[{"key":"loss","step":4,"value":1.2}]}""")
            as StreamEvent.MetricsAdded
        assertEquals(6L, metricsEv.runId)
        assertEquals("loss", metricsEv.rows[0].key)
        assertEquals(4.0, metricsEv.rows[0].step, 1e-6)
    }

    // ------------------------------------------------------------------ Status-change -> notification decision

    private fun fakeRun(
        id: Long,
        number: Int = 12,
        status: String = "running",
        mode: String = "batch",
        error: String? = null,
        summary: Map<String, Double> = mapOf("loss" to 0.25, "val_acc" to 0.934, "val_loss" to 0.381),
    ) = LabRun(
        id = id,
        number = number,
        title = "baseline",
        project = ProjectRef(1, "proj", "Proj"),
        notebook = NotebookRef(2, "resnet-cifar10", 1),
        runtime = RuntimeRef(4, "Kaggle", "kaggle"),
        mode = mode,
        status = status,
        error = error,
        params = emptyMap(),
        options = emptyMap(),
        summary = summary,
        progress = null,
        external = null,
        notes = "",
        tags = emptyList(),
        starred = false,
        createdBy = "demo",
        createdAt = "2026-12-13T10:00:00Z",
        startedAt = "2026-12-13T10:00:05Z",
        finishedAt = null,
        durationS = 1080.0,
        folder = "",
    )

    @Test
    fun trackerSeedsWithoutNotifyingThenNotifiesOnTransition() {
        val tracker = RunStatusTracker()
        val initial = listOf(
            fakeRun(1, number = 11, status = "succeeded"),
            fakeRun(2, number = 12, status = "running"),
            fakeRun(3, number = 13, status = "running", mode = "interactive"),
        )
        // First poll only seeds.
        assertTrue(tracker.observeBatch(initial).isEmpty())
        assertTrue(tracker.seeded)

        // Roundtrip persistence
        val restored = RunStatusTracker.fromJson(tracker.toJson())
        assertTrue(restored.seeded)
        assertEquals("running", restored.statusOf(2))

        // Run #12 finishes, #13 interactive ends -> only #12 notifies.
        val next = listOf(
            fakeRun(1, number = 11, status = "succeeded"), // already terminal
            fakeRun(2, number = 12, status = "succeeded"), // transitioned!
            fakeRun(3, number = 13, status = "ended", mode = "interactive"), // interactive ignored
        )
        val plans = restored.observeBatch(next)
        assertEquals(1, plans.size)
        val p = plans[0]
        assertEquals(CH_FINISHED, p.channel)
        assertEquals("#12 resnet-cifar10 finished on Kaggle", p.title)
        assertTrue(p.text.contains("18m 0s"))
        assertTrue(p.text.contains("val_acc 0.934"))
        assertTrue(p.text.contains("val_loss 0.381"))
        assertTrue(p.canRerun)

        // Polling the same terminal state again produces no duplicate notification.
        assertTrue(restored.observeBatch(next).isEmpty())
    }

    @Test
    fun failedRunNotifiesOnHighChannelWithErrorFirstLineAndRespectsPrefs() {
        val tracker = RunStatusTracker(seeded = true, statuses = mapOf(7L to "running"))
        val failed = fakeRun(
            id = 7,
            number = 15,
            status = "failed",
            error = "\u001B[31mRuntimeError: CUDA out of memory\u001B[0m\nsecond line details",
        )
        // Disabled in prefs -> no notification
        assertNull(notifyPlanFor(failed, NotifyPrefs(onFinished = true, onFailed = false)))

        val plan = tracker.observeOne(failed, NotifyPrefs(onFinished = true, onFailed = true))
        assertNotNull(plan)
        assertEquals(CH_FAILED, plan!!.channel)
        assertEquals("#15 resnet-cifar10 failed on Kaggle", plan.title)
        assertEquals("18m 0s · RuntimeError: CUDA out of memory", plan.text)
    }

    // ------------------------------------------------------------------ parameters cell parser

    @Test
    fun parseParametersCellExtractsSimpleLiteralsOnly() {
        val src = """
            # parameters: "Run as job" can override these
            epochs = 60
            lr: float = 1e-3  # cosine peak
            arch = "resnet50"
            note = 'hello # keep hash' # trailing comment
            use_amp = True
            cutoff = None
            layers = [64, 128]
            import torch
            model = build_model(arch)
            if epochs == 60:
                pass
        """.trimIndent()

        val parsed = parseParametersCell(src)
        assertEquals(
            listOf(
                ParamEntry("epochs", "60"),
                ParamEntry("lr", "1e-3"),
                ParamEntry("arch", "resnet50"),
                ParamEntry("note", "hello # keep hash"),
                ParamEntry("use_amp", "True"),
                ParamEntry("cutoff", "None"),
                ParamEntry("layers", "[64, 128]"),
            ),
            parsed,
        )

        assertEquals(60L, parseParamJsonValue("60"))
        assertEquals(0.001, parseParamJsonValue("1e-3") as Double, 1e-9)
        assertEquals(true, parseParamJsonValue("True"))
        assertEquals(false, parseParamJsonValue("false"))
        assertEquals(JSONObject.NULL, parseParamJsonValue("None"))
        assertEquals("vit-small", parseParamJsonValue("vit-small"))
    }

    // ------------------------------------------------------------------ \r collapsing and ANSI stripping

    @Test
    fun collapseCarriageReturnsHandlesTqdmAndCrlf() {
        val tqdm = "epoch 1\r\n  0%|   |\r 50%|===|\r100%|======|\nDone"
        assertEquals("epoch 1\n100%|======|\nDone", collapseCarriageReturns(tqdm))

        // Partial overwrite preserves untouched trailing characters
        assertEquals("XXcde", collapseCarriageReturns("abcde\rXX"))
    }

    @Test
    fun ansiStripAndParsePreserveReadableText() {
        val colored = "\u001B[1;31mValueError\u001B[0m: \u001B[36mbad shape\u001B[0m"
        assertEquals("ValueError: bad shape", stripAnsi(colored))

        val spans = parseAnsiSpans(colored)
        assertEquals(3, spans.size)
        assertEquals("ValueError", spans[0].text)
        assertEquals(31, spans[0].colorCode)
        assertTrue(spans[0].bold)
        assertEquals(": ", spans[1].text)
        assertNull(spans[1].colorCode)
        assertEquals("bad shape", spans[2].text)
        assertEquals(36, spans[2].colorCode)
    }

    // ------------------------------------------------------------------ metric chart downsampling & axis math

    @Test
    fun downsampleMetricsPreservesEndpointsCountAndSpike() {
        val raw = (0 until 1000).map { i ->
            val v = if (i == 500) 10.0 else 1.0
            MetricPoint(i.toDouble(), v)
        }
        val down = downsampleMetrics(raw, maxPoints = 50)
        assertEquals(50, down.size)
        assertEquals(raw.first(), down.first())
        assertEquals(raw.last(), down.last())
        assertTrue("Spike at step 500 should be preserved", down.any { it.value == 10.0 })
    }

    @Test
    fun niceAxisScaleHandlesNormalConstantAndTinyRanges() {
        val normal = niceAxisScale(0.12, 0.94, targetTicks = 4)
        assertTrue(normal.min <= 0.12)
        assertTrue(normal.max >= 0.94)
        assertTrue(normal.ticks.size >= 3)

        val constant = niceAxisScale(0.5, 0.5, targetTicks = 4)
        assertTrue(constant.min < 0.5)
        assertTrue(constant.max > 0.5)

        val tiny = niceAxisScale(1.2e-6, 1.0e-3, targetTicks = 4)
        assertTrue(tiny.min <= 1.2e-6)
        assertTrue(tiny.max >= 1.0e-3)

        val pts = listOf(MetricPoint(0.0, 2.0), MetricPoint(10.0, 1.0), MetricPoint(20.0, 0.5))
        assertEquals(10.0, nearestMetricPoint(pts, 12.0)!!.step, 1e-6)
    }

    @Test
    fun serverUrlValidation() {
        assertEquals("http://100.64.0.1:8900/", serverUrl("100.64.0.1:8900"))
        assertEquals("http://10.0.2.2:8903/", serverUrl("http://10.0.2.2:8903/"))
        assertEquals("https://lab.example.com/", serverUrl("https://lab.example.com"))
        assertNull(serverUrl(""))
        assertNull(serverUrl("ftp://100.64.0.1:8900"))
        assertNull(serverUrl("http://100.64.0.1:8900/extra"))
        assertNull(serverUrl("http://user@100.64.0.1:8900"))
    }
}
