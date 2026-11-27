import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { resultTable, table } from "../components/common/table.js";
import { submit } from "../hooks/submit.js";
import { el } from "../utils/dom.js";
import { cell, download, time } from "../utils/format.js";

const HandoverStates = Object.freeze({
  reserved: "待签占用", expired: "跨日回库", dispensed: "签署领标",
});

const LabelStates = Object.freeze({
  available: "在库", reserved: "待签占用", dispensed: "已领取",
});

function reviewForm(id, saved) {
  const form = el("form", {id: "review-form"},
    field("复核意见", el("textarea", {name: "note", required: true, minlength: 3, maxlength: 500, rows: 3})),
    errorText(), el("button", {type: "submit"}, "签署复核"));
  submit(form, async values => saved(await api.submitReview(id, {note: values.get("note")})));
  return form;
}

function signature(review) {
  return el("div", {"data-testid": "reviewed", class: "signature"},
    el("strong", {}, `已签署 · ${review.actor}`), el("p", {}, review.note), el("time", {}, time(review.created_at)));
}

function labelRegistration() {
  const form = el("form", {id: "label-form"},
    field("备用标清单", el("textarea", {
      name: "payload", spellcheck: "false", required: true, rows: 5,
    }, `{"labels":[{"workshop":"北间","code":"R-N001"},{"workshop":"北间","code":"R-N002"}]}`),
      "逐张登记，字段为 workshop 与 code。工作间按二进制区分，标号按目标排序规则验重。"),
    errorText(), el("button", {type: "submit"}, "登记备用标"));
  submit(form, async values => {
    let payload;
    try {
      payload = JSON.parse(values.get("payload"));
    } catch {
      throw new Error("备用标 JSON 无法解析，请检查括号、引号和逗号");
    }
    await api.registerLabels({payload});
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
  return form;
}

function labelInventory(labels) {
  if (!labels.length) return empty("库房还没有登记备用标。");
  return table(["工作间", "备用标号", "状态", "占用批次", "工票", "回库时间"],
    labels.map(label => [label.workshop, label.code, LabelStates[label.status] || label.status,
      label.run_id ?? "—", label.ticket_id ?? "—",
      label.status === "reserved" ? time(label.expires_at) : "—"]), "备用标库存");
}

function handoverAction(run, handler) {
  const issue = errorText();
  const button = el("button", {type: "button", onclick: async () => {
    button.disabled = true;
    issue.textContent = "";
    try {
      await handler();
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }}, "为需换号工票配标");
  return el("div", {class: "stack"}, button, issue);
}

function handoverPanel(run, handover, user) {
  const state = handover?.state;
  const manifest = handover?.manifest;
  const assigned = manifest?.assigned || [];
  const detail = !manifest ? empty("本批次尚未配标。先登记备用标，再在下方一次性配齐全卷。") :
    el("div", {class: "stack"},
      el("p", {}, `判定：${HandoverStates[state] || state} · 配标时间 ${time(manifest.reserved_at)}`),
      state === "reserved" ? el("p", {}, assigned.length ?
        `待签占用保留至 ${time(manifest.expires_at)}，跨日未签自动回库。` :
        "本批次无需换号，未占用备用标；签署后即可导出交接单。") : null,
      state === "expired" ? el("p", {}, "原单配标已跨日回库，请重新试写后再配标。") : null,
      assigned.length ? table(["工票 ID", "工作间", "备用标", "状态"],
        assigned.map(entry => [entry.ticket_id, entry.workshop, entry.code, LabelStates[entry.status] || entry.status]),
        "配标明细") : empty("本批次无需换号，未占用备用标。"));
  const canAssign = user.role === "operator" && run.status === "done" && !handover?.signed &&
    !manifest && state !== "expired";
  return section("改号交接 · 备用标配标", detail,
    canAssign ? handoverAction(run, () => api.assignHandover(run.id)) : null);
}

export async function handoverPage(config, user, route) {
  const runs = (await api.runs()).filter(item => item.status === "done");
  const run = route.id ? await api.run(route.id) : runs[0];
  if (!run?.result) return el("div", {class: "page"},
    pageHeading(config.modules[3], null), empty("成功执行一个批次后可以配标、签核和下载证据。"),
    el("a", {href: "#runs"}, config.modules[2]));

  const [handover, review, labels] = await Promise.all([api.handover(run.id), api.review(run.id), api.labels()]);
  const issue = errorText();
  const button = el("button", {type: "button", onclick: async () => {
    button.disabled = true;
    issue.textContent = "";
    try {
      await download(await api.export(run.id), `evidence-${run.id}.json`);
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }}, "导出证据");
  const signing = el("div", {});
  signing.append(review ? signature(review) : user.role === "reviewer" ?
    reviewForm(run.id, data => signing.replaceChildren(signature(data))) : empty("待复核员签署。"));
  const options = el("select", {"aria-label": "选择已完成的批次", onchange: event => {
    location.hash = `handover/${event.target.value}`;
  }}, runs.map(item => el("option", {value: item.id, selected: item.id === run.id}, `#${item.id} ${item.case_title}`)));
  return el("div", {class: "page evidence"},
    pageHeading(config.modules[3], run.case_title, button),
    issue, options,
    el("section", {class: "feature evidence-summary"}, el("div", {}, el("h2", {}, "批次判定"), el("p", {}, run.result.summary)),
      el("details", {}, el("summary", {}, "证据摘要"), el("code", {}, run.digest))),
    el("dl", {class: "metrics"}, Object.entries(run.result.metrics).map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, cell(value))))),
    handoverPanel(run, handover, user),
    user.role === "operator" ? section("备用标登记", labelRegistration()) : null,
    section("备用标库存", labelInventory(labels)),
    section("业务结果明细", run.result.rows.length ? resultTable(run.result.rows) : empty("此批次无明细。")),
    section("复核签署", signing));
}
