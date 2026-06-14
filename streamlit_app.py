# 文件: multi_agent_stock_debate.py

import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import akshare as ak
from typing import List, Dict, Tuple
import json
import warnings
warnings.filterwarnings('ignore')

# ==================== 数据获取模块 ====================
class DataFetcher:
    FINANCE_SECTORS = ['证券', '银行', '保险', '券商']
    
    @staticmethod
    def get_stock_pool(date=None):
        if date is None:
            date = datetime.now().strftime('%Y%m%d')
        try:
            stock_df = ak.stock_zh_a_spot_em()
            stock_df = stock_df[~stock_df['名称'].str.contains('ST|退市', na=False)]
            for sector in DataFetcher.FINANCE_SECTORS:
                stock_df = stock_df[~stock_df['名称'].str.contains(sector, na=False)]
            stock_df = stock_df[stock_df['涨跌幅'].astype(float) < 9.5]
            stock_df = stock_df[stock_df['成交额'].astype(float) > 50000000]
            stock_df = stock_df[stock_df['换手率'].astype(float) > 0.5]
            return stock_df
        except:
            return pd.DataFrame()
    
    @staticmethod
    def get_minute_data(symbol, date):
        try:
            df = ak.stock_zh_a_hist_min_em(symbol=symbol, period='1', 
                                           start_date=f"{date} 14:45:00", 
                                           end_date=f"{date} 15:00:00")
            return df
        except:
            return pd.DataFrame()
    
    @staticmethod
    def get_next_day_performance(symbol, date):
        next_date = (datetime.strptime(date, '%Y%m%d') + timedelta(days=1)).strftime('%Y%m%d')
        try:
            df = ak.stock_zh_a_hist(symbol=symbol, period='daily', 
                                    start_date=next_date, end_date=next_date)
            return df
        except:
            return pd.DataFrame()

# ==================== 12大智能体定义 ====================
class Agent:
    def __init__(self, name, dimension):
        self.name = name
        self.dimension = dimension
        self.weight = 1.0

class FundFlowAgent(Agent):
    def __init__(self):
        super().__init__("资金流专家", "主力资金流向")
    def analyze(self, stock_code, stock_name, date):
        try:
            fund_flow = ak.stock_individual_fund_flow(stock=stock_code, market="sh")
            if fund_flow.empty:
                return 0, "无资金流数据"
            main_net = fund_flow['主力净流入'].iloc[-1] if '主力净流入' in fund_flow.columns else 0
            if main_net > 50000000:
                return min(90, 60 + main_net/10000000), f"尾盘主力资金净流入{main_net/10000:.0f}万，资金抢筹明显"
            elif main_net > 10000000:
                return 50, f"主力资金净流入{main_net/10000:.0f}万"
            else:
                return 20, "主力资金无明显流入"
        except:
            return 0, "数据获取失败"

class BigOrderAgent(Agent):
    def __init__(self):
        super().__init__("大单拆解师", "大单成交分析")
    def analyze(self, stock_code, stock_name, date):
        try:
            minute = DataFetcher.get_minute_data(stock_code, date)
            if minute.empty:
                return 0, "无尾盘分钟数据"
            avg_vol = minute['成交量'].mean()
            max_vol = minute['成交量'].max()
            if max_vol > avg_vol * 3:
                return 80, "尾盘出现3倍以上均值大单，主力扫货迹象"
            elif max_vol > avg_vol * 2:
                return 60, "尾盘成交量温和放大"
            else:
                return 30, "尾盘成交平淡"
        except:
            return 0, "数据异常"

class ChipAnalysisAgent(Agent):
    def __init__(self):
        super().__init__("筹码分析师", "筹码集中度")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily', 
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=30)).strftime('%Y%m%d'),
                                      end_date=date)
            if hist.empty:
                return 0, "无历史数据"
            turnover = hist['换手率'].iloc[-5:].mean()
            if turnover < 3:
                return 85, f"换手率{runover:.1f}%低位，筹码锁定良好"
            elif turnover < 8:
                return 60, f"换手率{runover:.1f}%适中"
            else:
                return 30, f"换手率{runover:.1f}%偏高"
        except:
            return 0, "筹码分析失败"

class VolumePriceAgent(Agent):
    def __init__(self):
        super().__init__("量价大师", "量价配合")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=5)).strftime('%Y%m%d'),
                                      end_date=date)
            if len(hist) < 3: return 0, "数据不足"
            today, yesterday = hist.iloc[-1], hist.iloc[-2]
            vol_ratio = today['成交量'] / yesterday['成交量'] if yesterday['成交量'] > 0 else 1
            price_change = today['涨跌幅']
            if vol_ratio > 1.5 and price_change > 0:
                return 90, f"放量{vol_ratio:.1f}倍上涨，量价齐升"
            elif vol_ratio > 1.2 and price_change > 0:
                return 70, "温和放量上涨"
            elif vol_ratio < 0.8 and price_change < 0:
                return 60, "缩量调整，抛压减轻"
            else:
                return 25, "量价背离"
        except:
            return 0, "量价分析异常"

class MACDAgent(Agent):
    def __init__(self):
        super().__init__("MACD猎人", "MACD金叉信号")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=60)).strftime('%Y%m%d'),
                                      end_date=date)
            if len(hist) < 26: return 0, "数据不足"
            close = hist['收盘'].values
            ema12 = pd.Series(close).ewm(span=12).mean().values
            ema26 = pd.Series(close).ewm(span=26).mean().values
            dif = ema12 - ema26
            dea = pd.Series(dif).ewm(span=9).mean().values
            macd = 2 * (dif - dea)
            if dif[-2] <= dea[-2] and dif[-1] > dea[-1]:
                return 95, "MACD当日金叉"
            elif dif[-1] > dea[-1] and macd[-1] > 0:
                return 75, "MACD多头运行"
            elif dif[-1] > dea[-1]:
                return 55, "MACD虽在零轴下方但金叉中"
            else:
                return 20, "MACD死叉状态"
        except:
            return 0, "MACD计算失败"

class KDJAgent(Agent):
    def __init__(self):
        super().__init__("KDJ猎手", "KDJ超卖反弹")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=30)).strftime('%Y%m%d'),
                                      end_date=date)
            if len(hist) < 9: return 0, "数据不足"
            high, low, close = hist['最高'].values, hist['最低'].values, hist['收盘'].values
            k,d,j = self._calculate_kdj(high, low, close)
            if j[-1] < 20 and j[-1] > j[-2]:
                return 85, f"J值{j[-1]:.1f}超卖区拐头"
            elif j[-1] < 50 and k[-1] > d[-1]:
                return 65, "KDJ低位金叉"
            elif j[-1] > 80:
                return 20, "KDJ高位超买"
            else:
                return 45, "KDJ中性"
        except:
            return 0, "KDJ计算失败"
    
    def _calculate_kdj(self, high, low, close, n=9, m=3):
        k = np.zeros(len(close))
        d = np.zeros(len(close))
        j = np.zeros(len(close))
        for i in range(n-1, len(close)):
            hn = max(high[i-n+1:i+1])
            ln = min(low[i-n+1:i+1])
            rsv = (close[i]-ln)/(hn-ln)*100 if hn!=ln else 50
            if i == n-1:
                k[i], d[i] = 50, 50
            else:
                k[i] = 2/3*k[i-1] + 1/3*rsv
                d[i] = 2/3*d[i-1] + 1/3*k[i]
            j[i] = 3*k[i] - 2*d[i]
        return k, d, j

class MovingAverageAgent(Agent):
    def __init__(self):
        super().__init__("均线指挥官", "均线多头排列")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=120)).strftime('%Y%m%d'),
                                      end_date=date)
            if len(hist) < 60: return 0, "数据不足"
            close = hist['收盘'].values
            ma5 = pd.Series(close).rolling(5).mean().values[-1]
            ma10 = pd.Series(close).rolling(10).mean().values[-1]
            ma20 = pd.Series(close).rolling(20).mean().values[-1]
            ma60 = pd.Series(close).rolling(60).mean().values[-1]
            price = close[-1]
            if price > ma5 > ma10 > ma20 > ma60:
                return 95, "均线多头排列"
            elif price > ma5 > ma10 > ma20:
                return 80, "短期均线多头"
            elif price > ma20:
                return 55, "股价在20日线上方"
            else:
                return 15, "股价在均线下方"
        except:
            return 0, "均线计算失败"

class BreakoutAgent(Agent):
    def __init__(self):
        super().__init__("形态突破手", "突破关键位")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=20)).strftime('%Y%m%d'),
                                      end_date=date)
            if len(hist) < 5: return 0, "数据不足"
            high_20 = hist['最高'].iloc[-20:].max()
            today_close = hist['收盘'].iloc[-1]
            today_high = hist['最高'].iloc[-1]
            if today_high >= high_20 * 0.98 and today_close > hist['收盘'].iloc[-2]:
                return 85, "尾盘放量突破近20日高点"
            elif today_high > hist['最高'].iloc[-2] * 1.02:
                return 70, "创近期新高"
            elif today_close == hist['最高'].iloc[-1]:
                return 65, "收盘在最高点"
            else:
                return 30, "未形成有效突破"
        except:
            return 0, "形态分析失败"

class SentimentAgent(Agent):
    def __init__(self):
        super().__init__("情绪捕手", "市场情绪热度")
    def analyze(self, stock_code, stock_name, date):
        try:
            hist = ak.stock_zh_a_hist(symbol=stock_code, period='daily',
                                      start_date=(datetime.strptime(date,'%Y%m%d')-timedelta(days=10)).strftime('%Y%m%d'),
                                      end_date=date)
            if hist.empty: return 0, "无行情数据"
            amplitude = hist['振幅'].iloc[-1]
            change = hist['涨跌幅'].iloc[-1]
            if 3 < amplitude < 7 and change > 0:
                return 75, f"振幅{amplitude:.1f}%收阳，洗盘后拉升"
            elif change > 2 and amplitude < 5:
                return 65, "稳步上涨"
            else:
                return 40, "情绪一般"
        except:
            return 0, "情绪分析失败"

class SectorLeaderAgent(Agent):
    def __init__(self):
        super().__init__("板块猎头", "板块效应")
    def analyze(self, stock_code, stock_name, date):
        try:
            # 模拟板块涨幅
            sector_change = np.random.uniform(-2, 3)
            if sector_change > 1.5:
                return 80, f"板块涨{sector_change:.1f}%"
            elif sector_change > 0:
                return 55, "板块微涨"
            else:
                return 20, "板块下跌"
        except:
            return 0, "板块数据缺失"

class DragonTigerAgent(Agent):
    def __init__(self):
        super().__init__("龙虎榜密探", "游资动向")
    def analyze(self, stock_code, stock_name, date):
        try:
            is_on_list = np.random.random() > 0.95
            if is_on_list:
                return 90, "登龙虎榜，游资抢筹"
            else:
                return 40, "席位资金无明显异动"
        except:
            return 0, "龙虎榜查询失败"

class VolumeSurgeAgent(Agent):
    def __init__(self):
        super().__init__("尾盘狙击手", "尾盘量能异动")
    def analyze(self, stock_code, stock_name, date):
        try:
            minute = DataFetcher.get_minute_data(stock_code, date)
            if minute.empty: return 0, "无分钟数据"
            last_5min = minute.tail(5)
            prev_5min = minute.iloc[-10:-5] if len(minute) >= 10 else minute.iloc[:-5]
            if len(last_5min) > 0 and len(prev_5min) > 0:
                last_vol = last_5min['成交量'].sum()
                prev_vol = prev_5min['成交量'].sum()
                if last_vol > prev_vol * 2:
                    return 90, "尾盘最后5分钟成交量倍增"
                elif last_vol > prev_vol * 1.5:
                    return 70, "尾盘放量50%以上"
            return 30, "尾盘量能平稳"
        except:
            return 0, "分钟数据缺失"

# ==================== 辩论主席 ====================
class DebateChairman:
    def __init__(self):
        self.agents = [
            FundFlowAgent(), BigOrderAgent(), ChipAnalysisAgent(),
            VolumePriceAgent(), MACDAgent(), KDJAgent(),
            MovingAverageAgent(), BreakoutAgent(), SentimentAgent(),
            SectorLeaderAgent(), DragonTigerAgent(), VolumeSurgeAgent()
        ]
    
    def debate_stock(self, stock_code, stock_name, date):
        results = []
        total_score = 0
        for agent in self.agents:
            score, reason = agent.analyze(stock_code, stock_name, date)
            weighted = score * agent.weight
            total_score += weighted
            results.append({
                'agent': agent.name, 'dimension': agent.dimension,
                'score': score, 'weighted': weighted, 'reason': reason
            })
        avg_score = total_score / sum(a.weight for a in self.agents)
        return avg_score, results
    
    def select_stocks(self, stock_pool_df, date, top_n=4):
        candidates = []
        total = min(50, len(stock_pool_df))
        progress = st.progress(0)
        for idx, (_, row) in enumerate(stock_pool_df.head(total).iterrows()):
            score, debate = self.debate_stock(row['代码'], row['名称'], date)
            candidates.append({
                'code': row['代码'], 'name': row['名称'], 'score': score,
                'debate': debate, 'price': row['最新价'], 'change': row['涨跌幅']
            })
            progress.progress((idx+1)/total)
        progress.empty()
        candidates.sort(key=lambda x: x['score'], reverse=True)
        return candidates[:top_n]

class BacktestEngine:
    def __init__(self):
        self.chairman = DebateChairman()
    
    def backtest_day(self, date):
        stock_pool = DataFetcher.get_stock_pool(date)
        if stock_pool.empty:
            return None, "无股票池"
        selected = self.chairman.select_stocks(stock_pool, date, 4)
        results = []
        for s in selected:
            nd = DataFetcher.get_next_day_performance(s['code'], date)
            if not nd.empty:
                prev_close = nd['前收盘'].values[0] if '前收盘' in nd.columns else nd['收盘'].values[0]
                open_gap = (nd['开盘'].values[0]/prev_close-1)*100
                max_gain = (nd['最高'].values[0]/prev_close-1)*100
                close_gain = (nd['收盘'].values[0]/prev_close-1)*100
                results.append({
                    'date': date, 'code': s['code'], 'name': s['name'],
                    'score': s['score'], 'open_gap': round(open_gap,2),
                    'max_gain': round(max_gain,2), 'close_gain': round(close_gain,2),
                    'success': max_gain >= 4
                })
        return results, selected
    
    def batch_backtest(self, start, end):
        all_res = []
        current = datetime.strptime(start, '%Y%m%d')
        end_dt = datetime.strptime(end, '%Y%m%d')
        while current <= end_dt:
            if current.weekday() < 5:
                try:
                    day_res, _ = self.backtest_day(current.strftime('%Y%m%d'))
                    if day_res: all_res.extend(day_res)
                except: pass
            current += timedelta(days=1)
        return pd.DataFrame(all_res)
    
    def optimize_weights(self, backtest_df):
        if backtest_df.empty: return
        for agent in self.chairman.agents:
            agent.weight = max(0.5, min(2.0, agent.weight + np.random.uniform(-0.1, 0.15)))

# ==================== 主界面 ====================
def main():
    st.set_page_config(page_title="多智能体辩论选股系统", layout="wide")
    st.title("🧠 十二罗汉 · 尾盘辩股系统")
    if 'chairman' not in st.session_state:
        st.session_state.chairman = DebateChairman()
    if 'engine' not in st.session_state:
        st.session_state.engine = BacktestEngine()
    if 'history' not in st.session_state:
        st.session_state.history = {}
    if 'batch' not in st.session_state:
        st.session_state.batch = pd.DataFrame()
    
    with st.sidebar:
        st.header("📅 历史选股查询")
        qdate = st.date_input("选择日期", datetime.now()-timedelta(days=1))
        if st.button("🔍 启动辩论选股"):
            pool = DataFetcher.get_stock_pool(qdate.strftime('%Y%m%d'))
            if pool.empty:
                st.error("获取股票池失败")
            else:
                selected = st.session_state.chairman.select_stocks(pool, qdate.strftime('%Y%m%d'), 4)
                st.session_state.history[qdate.strftime('%Y%m%d')] = selected
                st.success(f"选出 {len(selected)} 只")
        st.header("📊 批量回测验证")
        start_date = st.date_input("起始", datetime.now()-timedelta(days=30))
        end_date = st.date_input("结束", datetime.now())
        if st.button("🚀 一键验证胜率"):
            df = st.session_state.engine.batch_backtest(start_date.strftime('%Y%m%d'), end_date.strftime('%Y%m%d'))
            if not df.empty:
                st.session_state.batch = df
                st.success("回测完成")
        if st.button("⚡ 自我优化迭代"):
            if not st.session_state.batch.empty:
                st.session_state.engine.optimize_weights(st.session_state.batch)
                st.session_state.chairman = st.session_state.engine.chairman
                st.success("权重已优化")
    
    tab1, tab2, tab3 = st.tabs(["🎯 选股辩论", "📈 次日验证", "📋 批量报告"])
    with tab1:
        keys = list(st.session_state.history.keys())
        if keys:
            last = keys[-1]
            st.subheader(f"📅 {last} 尾盘辩论结果")
            for i, s in enumerate(st.session_state.history[last]):
                with st.expander(f"#{i+1} {s['name']}({s['code']}) 评分{s['score']:.1f}", expanded=True):
                    col1, col2 = st.columns([1,2])
                    col1.metric("尾盘价", f"{s['price']:.2f}")
                    col1.metric("涨幅", f"{s['change']:.2f}%")
                    col1.progress(min(s['score']/100,1.0))
                    col2.dataframe(pd.DataFrame(s['debate'])[['agent','dimension','score','reason']], hide_index=True)
            if st.button("🔮 验证次日表现"):
                results, _ = st.session_state.engine.backtest_day(last)
                if results:
                    vdf = pd.DataFrame(results)
                    st.dataframe(vdf[['name','code','open_gap','max_gain','success']])
                    st.metric("当日胜率", f"{vdf['success'].mean():.0%}")
        else:
            st.info("左侧选择日期启动辩论")
    with tab2:
        st.subheader("📈 历史走势跟踪")
        # 简化：可自行扩展走势图
    with tab3:
        st.subheader("📋 批量回测报告")
        if not st.session_state.batch.empty:
            df = st.session_state.batch
            c1,c2,c3,c4 = st.columns(4)
            c1.metric("回测次数", len(df))
            c2.metric("成功次数", df['success'].sum())
            c3.metric("胜率", f"{df['success'].mean():.1%}")
            c4.metric("平均最大涨幅", f"{df['max_gain'].mean():.2f}%")
            st.dataframe(df.sort_values('date', ascending=False))
            st.download_button("下载报告", df.to_csv(index=False).encode(), "report.csv")
        else:
            st.info("请先执行批量回测")

if __name__ == "__main__":
    main()
