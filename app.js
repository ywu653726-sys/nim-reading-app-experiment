// 開發初期先設為 true 使用假資料；後端啟動後改為 false 並確認 API_BASE_URL
const USE_MOCK = false;
const API_BASE_URL = "http://127.0.0.1:8000";

const SAMPLE_TEXT =
  "隨著大型語言模型與推論加速技術的成熟，行動端應用程式已能即時處理長篇文本並提供結構化摘要。然而，在面對包含多重子句與專業術語的複雜長難句時，若缺乏語意拆解與白話轉譯，使用者仍容易在閱讀過程中產生認知負荷。";

const MOCK_RESPONSE = {
  status: "success",
  summary:
    "推論加速與大型語言模型讓行動 App 能快速整理長文摘要，但面對結構複雜或術語密集的長難句時，仍需要結構拆解與白話說明來降低閱讀負擔。",
  keywords: ["大型語言模型", "推論加速", "長篇文本", "長難句拆解", "認知負荷"],
  complex_sentences: [
    {
      original:
        "隨著大型語言模型與推論加速技術的成熟，行動端應用程式已能即時處理長篇文本並提供結構化摘要。",
      structure: "「隨著……」背景條件子句 ＋ 主句（主詞：行動端應用程式；述語：能即時處理長文並提供摘要）。",
      plain_explanation:
        "因為 AI 模型變快、變成熟，手機 App 現在可以很快幫你抓出長文章的重點整理。"
    },
    {
      original:
        "然而，在面對包含多重子句與專業術語的複雜長難句時，若缺乏語意拆解與白話轉譯，使用者仍容易在閱讀過程中產生認知負荷。",
      structure: "轉折語「然而」 ＋ 條件句（「在面對……時」與「若缺乏……」並存） ＋ 主句（使用者容易產生認知負荷）。",
      plain_explanation:
        "不過遇到句子很長、專有名詞又多的時候，如果沒有把句子拆開翻成白話，看久了還是會覺得腦袋很累。"
    }
  ],
  error_message: ""
};

let currentMode = "auto";

const modeButtons = document.querySelectorAll(".mode-btn");
const contentInput = document.getElementById("contentInput");
const sampleBtn = document.getElementById("sampleBtn");
const clearBtn = document.getElementById("clearBtn");
const analyzeBtn = document.getElementById("analyzeBtn");
const statusBox = document.getElementById("statusBox");
const resultSection = document.getElementById("resultSection");
const summaryText = document.getElementById("summaryText");
const keywordsList = document.getElementById("keywordsList");
const sentencesList = document.getElementById("sentencesList");

modeButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    modeButtons.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    currentMode = btn.dataset.mode;
  });
});

sampleBtn.addEventListener("click", () => {
  contentInput.value = SAMPLE_TEXT;
  hideStatus();
});

clearBtn.addEventListener("click", () => {
  contentInput.value = "";
  hideStatus();
  resultSection.classList.add("hidden");
});

analyzeBtn.addEventListener("click", handleAnalyze);

function showStatus(message, type = "info") {
  statusBox.textContent = message;
  statusBox.className = `status-box ${type}`;
}

function hideStatus() {
  statusBox.className = "status-box hidden";
  statusBox.textContent = "";
}

function setLoading(isLoading) {
  analyzeBtn.disabled = isLoading;
  sampleBtn.disabled = isLoading;
  clearBtn.disabled = isLoading;
  analyzeBtn.textContent = isLoading ? "解析中..." : "開始解析";
}

function renderResult(data) {
  summaryText.textContent = data.summary || "無摘要內容";

  keywordsList.innerHTML = "";
  (data.keywords || []).forEach((kw) => {
    const span = document.createElement("span");
    span.className = "keyword-tag";
    span.textContent = kw;
    keywordsList.appendChild(span);
  });

  sentencesList.innerHTML = "";
  const items = data.complex_sentences || [];
  if (items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "summary-text";
    empty.textContent = "目前沒有偵測到需要拆解的長難句。";
    sentencesList.appendChild(empty);
  } else {
    items.forEach((item, idx) => {
      const card = document.createElement("div");
      card.className = "sentence-item";
      card.innerHTML = `
        <div class="sentence-block">
          <span class="sentence-label">原句 #${idx + 1}</span>
          <p>${escapeHtml(item.original || "")}</p>
        </div>
        <div class="sentence-block">
          <span class="sentence-label">結構拆解</span>
          <p>${escapeHtml(item.structure || "")}</p>
        </div>
        <div class="sentence-block">
          <span class="sentence-label">白話說明</span>
          <p>${escapeHtml(item.plain_explanation || "")}</p>
        </div>
      `;
      sentencesList.appendChild(card);
    });
  }

  resultSection.classList.remove("hidden");
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function handleAnalyze() {
  const rawValue = contentInput.value.trim();
  if (!rawValue) {
    showStatus("請先輸入文章網址或貼上文字內容。", "error");
    return;
  }

  resultSection.classList.add("hidden");
  setLoading(true);
  showStatus("正在分析文章內容，請稍候...", "info");

  try {
    let data;
    if (USE_MOCK) {
      await new Promise((resolve) => setTimeout(resolve, 600));
      data = MOCK_RESPONSE;
    } else {
      const response = await fetch(`${API_BASE_URL}/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content: rawValue,
          input_type: currentMode
        })
      });

      if (!response.ok) {
        throw new Error(`伺服器回應異常（HTTP ${response.status}）`);
      }
      data = await response.json();
    }

    if (data.status === "error") {
      showStatus(data.error_message || "解析失敗，請稍後再試。", "error");
      return;
    }

    hideStatus();
    renderResult(data);
  } catch (err) {
    showStatus(`連線或解析發生錯誤：${err.message}`, "error");
  } finally {
    setLoading(false);
  }
}