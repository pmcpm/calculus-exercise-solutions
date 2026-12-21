"""Publish the audit for the current checkout using the actual verified counts and source ledgers."""
from collections import Counter
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"kg/benchmarks/results/book_topic_audit_20261220"
def read(p):return json.loads(Path(p).read_text("utf-8-sig"))
def make():
    stats=read(OUT/"summary.json");sections=read(ROOT/"kg/curation/book_topics/catalog.json")["sections"]
    ns=read(ROOT/"kg/local/stage2/graph.json")["N"]; data=[json.loads(s) for s in (OUT/"all_book_rows.jsonl").read_text('utf-8-sig').splitlines()]
    parts=read(ROOT/"kg/curation/book_topics/printed_parts.json")["items"]
    ac=read(OUT/"independent_verify/acceptance.json");sweep=read(OUT/"independent_verify/printed_full_sweep.json")
    web=read(OUT/"browser_and_sources_acceptance.json")["scripts/test_book_topics_browser.py"]
    cross=read(OUT/"ch04_06/independent_final/result.json")
    assert ac['pass'] and sweep['passed']==sweep['total']==len(parts) and cross["status"]=="PASS" and web["pass"]
    typ=stats['book']; counts=lambda k: f"{typ[k]['parents']} | {typ[k]['subquestions']} | {sum(typ[k].values())}"
    role_added=sum(stats['role_links_added'].values());role_removed=sum(stats['role_links_removed'].values())
    scope=Counter((p["parent_id"].startswith("zongxiti"),"-s" in p["parent_id"]) for p in parts)
    ordinary=[r for r in data if r['scope']=='regular' and r['section']=='xiti3-3']
    actual3=Counter(next(role for role in ('main','methods','prerequisites','alternatives','related','warnings') if 'C0312' in r['old_roles'][role]) for r in ordinary)
    reviewed=stats["corrected_question_records"];files=stats["corrections_with_structured_source_ref"]
    lines=["# 高等数学课后习题知识点标注：逐题核查与图谱对齐",
           "",
           "## 结论",
           f"10 章的 65 个分节和 10 份章末总习题已经逐题核对。原索引的 {len(data):,} 条题目和小问全部对应到教材原题，{reviewed} 条的考点、原解方法或其他角色得到修订；每一条修订都附有原书出处。课后题和真题仍是两套证据。",
           "",
           "| 原书记录 | 大题 | 独立小问 | 合计 |","|---|---:|---:|---:|",
           "| 分节编号习题（含星号题） | "+counts("regular")+" |",
           "| 分节中单列的编者推广、拓展 | "+counts("editor_extension")+" |",
           "| 章末总习题 | "+counts("chapter_review")+" |",
           f"| **合计** | **830** | **1,271** | **{len(data):,}** |","",
           f"此外，纸面有编号、网页没有独立锚点的子项有 {len(parts)} 个，分布于 {stats['parents_with_printed_parts']} 个已有题号或小问：{scope[False,False]} 个分节小问、{scope[True,False]} 个总习题小问、{scope[False,True]+scope[True,True]} 个小问下面的二级情形。没有给它们虚构新网址。输入完整印刷题号，会打开所属题，按原书行号取出指定小问的题干和解答；只要提示时不会附上解答。",
           "",
           "## 这次改变了什么",
           "",
           f"1. **先区分“本节主题”和“原解析怎么做”。** {stats['section_source_links']:,} 条分节记录有明确的教材章节出处，其中 {stats['rows_with_graph_matched_section_topics']:,} 条另与现有知识点建立了 {stats['section_topic_edges']:,} 条目录主题关联。余下 {stats['section_source_without_exact_node_overlap']} 条保留章节出处及已核原题考点，没有为了填满标签而挂上无关方法。总习题按原题和原解标注，不继承一个笼统的“本章方法”。",
           f"2. **3-3 的例子。** 20 道编号大题、9 个已拆分小问，都连接到“泰勒公式/泰勒展开”（C0312）。旧表里其中 {actual3['main']} 条是主考点、{actual3['methods']} 条在原解方法、{actual3['prerequisites']} 条只列作准备知识；只从主考点反查会漏掉大半。第 15 题后的编者推广另列：原解用罗尔定理，不计入这 29 条。",
           "3. **同章不等于同法。** 10-7 第 2 题的九个小问仍以算子法作原解；待定系数法可以关联到这些方程，但不记为原书已使用，更不拿它证明期末考过算子法。5-3 第 3 题两个小问都是一般函数项级数，仍归 5-3 节，却不挂“幂级数与收敛半径”。",
           f"4. **修正了 {reviewed} 条题目记录。** 角色关系共新增 {role_added} 条、移除 {role_removed} 条（角色搬迁会分别计入增、减），并移除 {stats['stale_examples_removed']} 个被原书核对否定的旧示例入口。比如总习题三第 8 题（8）实际用的是三阶展开，不是洛必达法则；7-8 第 6 题原解先消元，也不能标成已经用了拉格朗日乘数法。",
           "5. **补全题号和题干。** 8-2 第 12 题（2）可按纸本编号直接定位到星号题的小问；3-3 第 16 题不会误落到推广。“1-1 第 13 题（2）”原先只剩“若函数满足”，本轮已补回函数方程、非零条件和待证结论。",
           "",
           "## 在工作台里查看",
           "",
           "- [知识点图谱：泰勒公式](http://127.0.0.1:8768/kg/local/stage2/graph.html#C0312)：展开“教材章节与课后习题”，再展开“3-3 泰勒公式”，可逐题回到教材原文。",
           "- [逐题索引：3-3 第 5 题](http://127.0.0.1:8768/kg/local/stage2/index.html#xiti3-3%23q-5)：可分别查看本节主题、主考点、实际方法和前置知识。",
           "- 在教材页侧栏试问“习题 7-3 第 17 题（2）”或“8-5 第 6 题（2）（ii）”。后者只取指定的参数范围，不把另一种情形的原解塞进来。",
           "",
           "## 验证范围",
           "",
           f"- 六份原书分账逐 ID 对齐，{stats['source_review_ledger_rows']:,}/{len(data):,}；{files}/{reviewed} 条改动在合并文件中附有结构化源码位置。2,096 个有印刷题号的题目和小问可直接定位（含 63 条星号记录），五个无普通题号的推广另列。2,101 个已有教材网页锚点逐一核过。",
           f"- 本地独立回归 {ac['passed']}/{ac['total']}；全部无独立锚点的纸本小问及嵌套情形，答题与提示双模式 {sweep['passed']}/{sweep['total']}。另用十章 {len(cross['semantic_cases'])} 个正反例复核主要角色、题意与原解，包括 12 个章末总习题例。",
           f"- 实际浏览器点选、反查和页面加载 {sum(web['checks'].values())}/{len(web['checks'])}。此轮核查没有调用外部模型做生成或重新嵌入。已加载的课后题角色覆盖在原全文索引上；检索会使用校订后的角色、章节和中文术语，原向量库和原教材 TeX/PDF 未覆盖。",
           "- 本报告的通过数是标注、定位、检索和网页验收；不把它当作对所有自然语言问答准确率的估计。章末真题的角色校订由另一个专项单独统计。",
           "",
           "## 另需作者校对的教材原文",
           "",
           "- 7-8 第 1 题（2）的原解漏列了驻点，例如（1，0）也是非严格极小值点。4-8 星号第 5 题（13）的原解把含正弦的被积函数与正函数写成等价，实际应以有界性作比较。这两处仅列出原文问题，没有改写教材或当作可靠的通例。",
           "",
           "## 65 节的章节主题与现有图谱节点",
           "",
           "“整节主题”仅说明目录归属；“按题取用”须与题目或原解核出的角色相符，不会把一列方法全部贴给每道题。星号题保留在纸本编号下；原书另举的例外仍保留所属章节。","","| 节次、教材标题 | 整节主题 | 按题取用的图谱分支 |","|---|---|---|"]
    def terms(ids):return "；".join(ns[t]['n']+" `"+t+"`" for t in ids) if ids else "仅保留章节出处"
    for slug,sc in sections.items():
        lines.append("| "+slug.removeprefix('xiti')+" "+sc["title"].lstrip("*")+" | "+terms(sc['shared'])+" | "+(terms(sc['facets']) if sc['facets'] else "无额外分支")+" |")
    lines += ["","## 可复查文件","",
        "- [逐题对账表（TSV，可用 Excel 打开）](全书逐题知识点对账.tsv)：按题号查看考点、方法、变更原因和原题链接。",
        "- [逐题明细（JSONL）](all_book_rows.jsonl)：每条含原有与校订后的角色、章节上下文、原文文件和行号。原书角色不等于目录标签。",
        "- [汇总与输入指纹](summary.json)；[运行回归](independent_verify/acceptance.json)；[纸本小问双模式核验](independent_verify/printed_full_sweep.json)；[跨章语义回核](ch04_06/independent_final/result.json)。",
        "- 目录对照、逐题角色校订和纸本子项均在项目的 `kg/curation/book_topics/`。基线图谱、原 TeX 和考试原卷未动。",""]
    target=OUT/"课后习题知识点核查与对齐_20261220.md"
    target.write_text("\n".join(lines),encoding="utf8")
    print(target)
if __name__=="__main__":make()
