let currentLog = [];
let currentRun = null;
let currentResponses = [];
let currentScores = [];

function escapeHtml(value) {
    return String(value == null ? '' : value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function setModel(name) {
    document.getElementById('modelName').value = name;
}

function log(msg, type) {
    currentLog.push({msg: msg, type: type || 'info'});
    var area = document.getElementById('logArea');
    area.style.display = 'block';
    var html = '';
    for (var i = 0; i < currentLog.length; i++) {
        html += '<div class="' + escapeHtml(currentLog[i].type) + '">' + escapeHtml(currentLog[i].msg) + '</div>';
    }
    area.innerHTML = html;
    area.scrollTop = area.scrollHeight;
}

function setStatus(msg, type) {
    var bar = document.getElementById('statusBar');
    bar.textContent = msg;
    bar.className = 'status-bar ' + type;
}

function setHero(score, title, subtitle, recommendations) {
    var scoreEl = document.getElementById('heroScore');
    var titleEl = document.getElementById('heroTitle');
    var subtitleEl = document.getElementById('heroSubtitle');
    var riskEl = document.getElementById('riskList');

    if (scoreEl) scoreEl.textContent = score == null ? '--' : score;
    if (titleEl) titleEl.textContent = title || '等待评估';
    if (subtitleEl) subtitleEl.textContent = subtitle || '运行后将显示综合可信度、风险等级、关键告警和可复核证据。';

    if (!riskEl) return;
    if (!recommendations || !recommendations.length) {
        riskEl.innerHTML = '';
        return;
    }
    var html = '';
    for (var i = 0; i < Math.min(recommendations.length, 3); i++) {
        html += '<div class="risk-item">' + escapeHtml(recommendations[i]) + '</div>';
    }
    riskEl.innerHTML = html;
}

function finishRun(runBtn, label, statusType) {
    if (currentRun && currentRun.abort) {
        currentRun.abort = null;
    }
    runBtn.disabled = false;
    runBtn.textContent = '运行评估';
    if (label) setStatus(label, statusType || 'success');
}

function runTest() {
    var runBtn = document.getElementById('runBtn');
    if (!runBtn) {
        alert('错误：页面未正确加载，请刷新页面。');
        return;
    }
    if (runBtn.disabled) return;
    runBtn.disabled = true;
    runBtn.textContent = '执行中...';

    currentLog = [];
    currentResponses = [];
    currentScores = [];
    var logArea = document.getElementById('logArea');
    logArea.style.display = 'block';
    logArea.innerHTML = '';
    renderResponses();
    renderScores();
    setHero(null, '评估进行中', '正在执行协议、身份、能力、安全和输出特征探针。完成后会生成客户可读的风险结论。', []);
    setStatus('正在执行评估...', 'running');

    var config = getRunConfig();
    if (!config) {
        finishRun(runBtn);
        return;
    }

    log('[*] Model API Verifier 评估开始', 'info');
    log('[*] 目标模型: ' + config.model_name, 'info');
    log('[*] API地址: ' + config.base_url, 'info');

    currentRun = {};
    if (window.fetch && window.ReadableStream && window.TextDecoder) {
        runWithFetchStream(config, runBtn);
    } else {
        log('[*] 当前浏览器不支持 fetch 流式读取，已切换到 XHR 兼容模式', 'info');
        runWithXHRStream(config, runBtn);
    }
}

function getRunConfig() {
    var concurrency = parseInt(document.getElementById('concurrency').value, 10);
    var temperature = parseFloat(document.getElementById('temperature').value);
    var config = {
        api_key: document.getElementById('apiKey').value.trim(),
        model_name: document.getElementById('modelName').value.trim(),
        base_url: document.getElementById('baseUrl').value.trim(),
        concurrency: isNaN(concurrency) ? 3 : concurrency,
        temperature: isNaN(temperature) ? 0.7 : temperature,
        cache_enabled: false
    };

    if (!config.model_name) {
        log('[!] 请填写声明模型名称', 'error');
        setStatus('请填写声明模型名称', 'error');
        return null;
    }
    if (!config.base_url) {
        log('[!] 请填写 API Base URL', 'error');
        setStatus('请填写 API Base URL', 'error');
        return null;
    }

    return config;
}

function runWithFetchStream(config, runBtn) {
    var controller = window.AbortController ? new AbortController() : null;
    if (controller) currentRun.abort = function() { controller.abort(); };

    fetch('/api/run', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(config),
        cache: 'no-store',
        signal: controller ? controller.signal : undefined
    })
    .then(function(response) {
        if (!response.ok) {
            throw new Error('HTTP ' + response.status + ': ' + response.statusText);
        }
        if (!response.body || !response.body.getReader) {
            log('[*] fetch 响应不支持流式读取，已切换到 XHR 兼容模式', 'info');
            runWithXHRStream(config, runBtn);
            return;
        }
        var reader = response.body.getReader();
        var decoder = new TextDecoder();
        var buffer = '';

        function readStream() {
            reader.read().then(function(result) {
                if (result.done) {
                    processSSEBuffer(buffer, true);
                    finishRun(runBtn);
                    return;
                }

                buffer += decoder.decode(result.value, {stream: true});
                buffer = processSSEBuffer(buffer, false);

                readStream();
            }).catch(function(err) {
                log('[!] SSE读取错误: ' + err.message, 'error');
                setStatus('连接中断: ' + err.message, 'error');
                finishRun(runBtn);
            });
        }

        readStream();
    })
    .catch(function(err) {
        log('[!] 请求失败: ' + err.message, 'error');
        setStatus('请求失败: ' + err.message, 'error');
        finishRun(runBtn);
    });
}

function runWithXHRStream(config, runBtn) {
    var xhr = new XMLHttpRequest();
    var seen = 0;
    var buffer = '';

    currentRun.abort = function() { xhr.abort(); };
    xhr.open('POST', '/api/run', true);
    xhr.setRequestHeader('Content-Type', 'application/json');
    xhr.setRequestHeader('Cache-Control', 'no-cache');

    xhr.onprogress = function() {
        var chunk = xhr.responseText.slice(seen);
        seen = xhr.responseText.length;
        buffer = processSSEBuffer(buffer + chunk, false);
    };

    xhr.onload = function() {
        if (xhr.status < 200 || xhr.status >= 300) {
            log('[!] 请求失败: HTTP ' + xhr.status + ' ' + xhr.statusText, 'error');
            setStatus('请求失败: HTTP ' + xhr.status, 'error');
        } else {
            buffer = processSSEBuffer(buffer + xhr.responseText.slice(seen), true);
        }
        finishRun(runBtn);
    };

    xhr.onerror = function() {
        log('[!] 请求失败: 网络错误或连接被浏览器中断', 'error');
        setStatus('请求失败: 网络错误', 'error');
        finishRun(runBtn);
    };

    xhr.send(JSON.stringify(config));
}

function processSSEBuffer(buffer, flush) {
    var normalized = buffer.replace(/\r\n/g, '\n');
    var events = normalized.split('\n\n');
    if (!flush) {
        buffer = events.pop();
    } else {
        buffer = '';
    }

    for (var i = 0; i < events.length; i++) {
        parseSSEEvent(events[i]);
    }
    if (flush && events.length === 0 && normalized.trim()) {
        parseSSEEvent(normalized);
    }

    return buffer;
}

function parseSSEEvent(rawEvent) {
    var lines = rawEvent.split('\n');
    var dataLines = [];
    for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trimEnd ? lines[i].trimEnd() : lines[i].replace(/\s+$/, '');
        if (line.indexOf('data:') === 0) {
            dataLines.push(line.slice(5).trimStart ? line.slice(5).trimStart() : line.slice(5).replace(/^\s+/, ''));
        }
    }
    if (dataLines.length === 0) return;

    var payload = dataLines.join('\n');
    try {
        handleSSEData(JSON.parse(payload));
    } catch (e) {
        console.warn('SSE parse error:', e, payload);
        log('[!] SSE消息解析失败: ' + e.message, 'error');
    }
}

function handleSSEData(data) {
    switch (data.type) {
        case 'log':
            log(data.message, data.level || 'info');
            break;
        case 'progress':
            log(data.message, 'progress');
            break;
        case 'response':
            addResponse(data);
            break;
        case 'score_detail':
            addScore(data);
            break;
        case 'error':
            log(data.message, 'error');
            setStatus('评估出错', 'error');
            break;
        case 'complete':
            log('评估完成! 总分: ' + data.score, 'success');
            setStatus('评估完成! 总分: ' + data.score, 'success');
            setHero(
                data.score,
                data.risk_level || '评估完成',
                '综合分越接近 100，表示越不像偷换模型或套皮中转。下方检查项和 AI 回复可用于复核。',
                data.recommendations || []
            );
            loadHistory();
            break;
        case 'report_url':
            window.open(data.url, '_blank');
            break;
        default:
            log('[?] 未知消息: ' + JSON.stringify(data), 'info');
    }
}

function addResponse(data) {
    currentResponses.push(data);
    renderResponses();
}

function renderResponses() {
    var list = document.getElementById('responseList');
    if (!list) return;
    if (!currentResponses.length) {
        list.innerHTML = '<div class="empty-state">运行评估后，这里会显示每个探针的问题、AI原始回复和请求状态。</div>';
        return;
    }

    var html = '';
    for (var i = 0; i < currentResponses.length; i++) {
        var item = currentResponses[i];
        var title = escapeHtml(item.case_id || 'case') + ' · ' + escapeHtml(item.description || '');
        var meta = escapeHtml(item.stage || '') +
            ' | model: ' + escapeHtml(item.model_declared || '-') +
            ' | latency: ' + escapeHtml(Math.round(item.latency_ms || 0)) + 'ms';
        var status = item.status === 'OK' ? 'OK' : 'FAIL';
        var answer = item.error ? item.error : (item.response_text || '');
        html += '<details class="response-item">' +
            '<summary>' +
                '<div><div class="response-title">' + title + '</div>' +
                '<div class="response-meta">' + meta + '</div></div>' +
                '<div class="response-badge">' + escapeHtml(status) + '</div>' +
            '</summary>' +
            '<div class="response-body">' +
                '<div class="qa-block"><div class="qa-label">Probe</div><div class="qa-text">' + escapeHtml(item.prompt || '') + '</div></div>' +
                '<div class="qa-block"><div class="qa-label">AI Response</div><div class="qa-text">' + escapeHtml(answer) + '</div></div>' +
            '</div>' +
        '</details>';
    }
    list.innerHTML = html;
}

function addScore(data) {
    currentScores.push(data);
    renderScores();
}

function renderScores() {
    var area = document.getElementById('scoreArea');
    if (!area) return;
    if (!currentScores.length) {
        area.className = 'score-grid';
        area.innerHTML = '';
        return;
    }

    var html = '';
    for (var i = 0; i < currentScores.length; i++) {
        var item = currentScores[i];
        html += '<div class="score-box">' +
            '<div class="label">' + escapeHtml(item.display_name || item.name || '') + '</div>' +
            '<div class="value">' + escapeHtml(item.score) + '</div>' +
            '<div class="response-meta">权重 ' + escapeHtml(Math.round((item.weight || 0) * 100)) +
            '% · 加权 ' + escapeHtml(item.weighted_score) + '</div>' +
            '<div class="summary">' + escapeHtml(item.summary || '') + '</div>' +
        '</div>';
    }
    area.className = 'score-grid show';
    area.innerHTML = html;
}

function loadHistory() {
    fetch('/api/history')
    .then(function(r) { return r.json(); })
    .then(function(data) {
        var list = document.getElementById('historyList');
        if (!data.history || data.history.length === 0) {
            list.innerHTML = '<div class="empty-state">暂无评估记录</div>';
            return;
        }
        var html = '';
        for (var i = 0; i < data.history.length; i++) {
            var item = data.history[i];
            html += '<div class="history-item">' +
                '<div><div style="font-weight:600;">' + escapeHtml(item.model_name) + '</div>' +
                '<div class="meta">' + escapeHtml(item.timestamp) + ' | ' + escapeHtml(item.base_url) + '</div></div>' +
                '<div class="score">' + escapeHtml(item.score) + '分' +
                ' <span style="font-size:12px;font-weight:400;color:#64748b;">(' + escapeHtml(item.risk_level) + ')</span></div>' +
                '<div class="actions"><a class="view-link" href="/report/' + encodeURIComponent(item.report_file) + '" target="_blank">查看报告</a></div>' +
                '</div>';
        }
        list.innerHTML = html;
    })
    .catch(function(err) {
        console.error('加载历史失败:', err);
    });
}

// 页面加载时加载历史
loadHistory();
