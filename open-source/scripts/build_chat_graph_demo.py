"""Two fixed examples for the Chat design. Does not call a model or a server."""
from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
folder=root/'kg/local/taxonomy'
html=(folder/'知识图谱.html').read_text(encoding='utf8')
g=json.JSONDecoder().raw_decode(html.split('const {N,E,R,Q,I,C,H}=',1)[1])[0]
examples=[
dict(ref='xiti9-6#q-2',title='习题 9-6　·　第 2 题（1）',chapter='第九章　曲线积分与曲面积分',
     prompt='用斯托克斯公式计算沿圆周 C 的曲线积分。C 位于 z=0 平面，从 z 轴正向看沿逆时针方向绕行。',
     formula='∮ᴄ (x²y³ dx + dy + dz)　　x² + y² = a²',
     steps=['选圆周围成的圆盘。右手四指沿逆时针方向弯曲，拇指指向 z 轴正向，所以取上侧。','取 P=x²y³，Q=1，R=1。单位法向量为 (0,0,1)，只需计算 Qₓ−Pᵧ=−3x²y²。','在圆盘上用极坐标积分，得到 −πa⁶/8。'],
     ask='这里为什么要取上侧？如果我取下侧呢？',
     answer='从上面看，题设的绕行方向为逆时针。用右手四指沿这个方向弯曲，拇指就指向上方，对应单位法向量 (0,0,1)。若选下侧，边界的正向也会反过来。要保留题设走向，就得在曲面积分前补一个负号。',
     paths=[['C0926','C0918','C0606'],['C0926','M0721','C0612'],['C0926','C0928','C0708']],cited=2),
dict(ref='zongxiti4#q-28',title='总习题 4　·　第 28 题（2）',chapter='第四章　一元函数积分学及其应用',
     prompt='设 f 在 [−a,a] 上有连续二阶导数，a>0，且 f(0)=0。证明至少存在一点 η∈[−a,a]，使下式成立。',
     formula='a³ f″(η) = 3 ∫[−a,a] f(x) dx',
     steps=['法二令 F(x)=∫[−x,x] f(t) dt。由变限积分求导，F(0)=F′(0)=F″(0)=0。','在零点展开得 F(a)=a³[f″(ξ)+f″(−ξ)]/6，其中 0<ξ<a。','由介值定理，两个二阶导数值的平均值可写成 f″(η)，代回即得结论。'],
     ask='为什么能把两个不同点的二阶导数合成一个？',
     answer='取的是两个函数值的平均数。它一定在 f″(−ξ) 和 f″(ξ) 之间。由于 f″ 在 [−ξ,ξ] 连续，存在 η 使 f″(η) 恰好等于这个平均数。即使 ξ 和 −ξ 关于原点对称，这个平均数也未必等于 f″(0)。',
     paths=[['M0318','C0137','C0131'],['M0318','C0137','C0410'],['M0318','C0314','C0312']],cited=2)]
pairs={frozenset(e[:2]):e for e in g['E']}
for ex in examples:
    assert ex['ref'] in g['R']
    for path in ex['paths']:
        assert all(frozenset([a,b]) in pairs for a,b in zip(path,path[1:]))
data=dict(nodes=g['N'],edges=[e[:6] for e in g['E']],refs=g['R'],examples=examples)
s=(root/'scripts/chat_graph_demo.html').read_text(encoding='utf8')
out=s.replace('/*SNAPSHOT*/',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/'))
(folder/'回答子图.html').write_text(out,encoding='utf8',newline='\n')
print('Chat prototype',len(examples),'examples',len(data['edges']),'links')
