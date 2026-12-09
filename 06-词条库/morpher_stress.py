# -*- coding: utf-8 -*-
"""Morpher 重音标注 —— 鲁棒调用器（解决本机代理间歇 502/超时问题）

用法：
  python morpher_stress.py "слово1 слово2 слово3"
  python morpher_stress.py --file words.txt        # 每行/空格分隔的词
  python morpher_stress.py --stdin < words.txt

策略（自动轮换，直到成功）：
  1. 动态读取当前 HTTPS_PROXY 环境变量（端口每次会话漂移）
  2. 端点轮换：http://ws3... / https://ws3...
  3. 每条通道多次重试 + 递增退避
  4. 成功即返回，全部失败则明确报错（不静默）

依据：morpher.ru/ws3 官方文档 —— addstressmarks 仅 POST，text/plain; charset=utf-8。
"""
import os, sys, time, urllib.request, urllib.error, ssl

ENDPOINTS = [
    "http://ws3.morpher.ru/russian/addstressmarks",
    "https://ws3.morpher.ru/russian/addstressmarks",
]
CTX = ssl.create_default_context()
RETRIES_PER_ENDPOINT = 4

def current_proxy():
    """从环境变量读当前代理；返回 (http_proxy, https_proxy) 供 urllib 使用"""
    hp = os.environ.get('HTTP_PROXY') or os.environ.get('http_proxy') or ''
    sp = os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy') or ''
    return hp, sp

def call_once(url, text, proxy_url=None, timeout=18):
    """单次调用。proxy_url=None 表示直连；否则用指定代理"""
    data = text.encode('utf-8')
    req = urllib.request.Request(
        url, data=data,
        headers={'Content-Type': 'text/plain; charset=utf-8',
                 'User-Agent': 'Mozilla/5.0 (study-stress-check)'},
        method='POST')
    handlers = []
    if proxy_url:
        handlers.append(urllib.request.ProxyHandler({'http': proxy_url, 'https': proxy_url}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))  # 强制直连
    handlers.append(urllib.request.HTTPSHandler(context=CTX))
    opener = urllib.request.build_opener(*handlers)
    with opener.open(req, timeout=timeout) as resp:
        return resp.read().decode('utf-8', 'replace')

def stress(text):
    """返回带重音的文本；全部通道失败则抛 RuntimeError 并附诊断"""
    hp, sp = current_proxy()
    # 通道顺序：当前代理(http) -> 当前代理(https) -> 直连
    channels = []
    if hp: channels.append(('proxy-http', hp))
    if sp and sp != hp: channels.append(('proxy-https', sp))
    channels.append(('direct', None))

    errors = []
    for ep in ENDPOINTS:
        for label, proxy in channels:
            for attempt in range(1, RETRIES_PER_ENDPOINT + 1):
                try:
                    out = call_once(ep, text, proxy, timeout=18)
                    # 校验：必须是纯文本结果，不含 XML error
                    if '<error' in out or 'upstream' in out.lower():
                        raise ValueError('bad response: ' + out[:80])
                    return out.strip()
                except Exception as e:
                    errors.append(f"{ep} via {label} #{attempt}: {type(e).__name__} {str(e)[:60]}")
                    time.sleep(1.5 * attempt)  # 递增退避
    raise RuntimeError("Morpher 全部通道失败。诊断：\n" + "\n".join(errors[:20]))

def get_words():
    args = sys.argv[1:]
    if not args:
        return sys.stdin.read().strip()
    if args[0] == '--file':
        return ' '.join(open(args[1], encoding='utf-8').read().split())
    if args[0] == '--stdin':
        return sys.stdin.read().strip()
    return ' '.join(args)

if __name__ == '__main__':
    text = get_words()
    if not text:
        print('用法: python morpher_stress.py "слово1 слово2"'); sys.exit(1)
    print('[输入]', text)
    try:
        result = stress(text)
        print('[结果]', result)
    except RuntimeError as e:
        print('[失败]', e); sys.exit(2)
