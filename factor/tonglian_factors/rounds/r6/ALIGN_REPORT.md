# ALIGN_REPORT — r6 通联全库复现 (对通联真值逐值对齐)

> 生成: `exploration/align_report.py` (只汇总已有核对表, 不重算) · SPEC §13 · 2026-11-28

## 1 对齐方式

- 锚点 = 通联 (DataYes) 原表采样包: H2L 122 / DER 247 / 集合竞价 24 列的 15 个采样月真值; 没有公式文档, 每列公式都对真值反推 (SPEC §13)。
- 一致度 = 本地值与真值逐日截面秩相关的中位数 (逐笔 / 快照 / 竞价类 195 个真值日全量核对; 分钟线类 2024-05 整月管线核对; H2L 取 DER 20 日变换与分钟线直接日值较优)。
- 收录规则 (SPEC §13.2 / §13.8): ≥ 0.95 = 复现; 0.80 ~ 0.95 = 近似 (收录, 记残差); < 0.80 不收录。同来源同变换的重复列只留一个, 其余记别名。

## 2 结论

- 收录 255 个: 复现 178 / 近似 77; 一致度中位 0.9787, 最低 0.8021。
- 未收录 99 个 (一致度 < 0.80, 清单 `align/unreplicated.csv`)。
- 近似类的残差来源已在 SPEC §13.10 ~ §13.13 逐列记录 (口径未破全 / 代理量 / 依赖数据差异), 入库按「通过但有已解释残差」处理。
- 尾盘小单三个 (L2_TAIL_*) 复现 FAA 脚本, 无通联真值, 不在本报告的对齐范围, 本批不入库。

## 3 分组汇总

| 来源 | 类型 | 复现 | 近似 | 一致度中位 |
|---|---|---:|---:|---:|
| 分钟线 (米筐 1 分钟线) | DER 日值 | 51 | 26 | 0.9829 |
| 分钟线 (米筐 1 分钟线) | H2L (20 日 / 10 日滚动) | 48 | 31 | 0.9647 |
| 逐笔 / 快照 / 竞价 (level2 本地两层聚合) | DER 日值 | 79 | 20 | 0.9863 |

## 4 数据层已知差异 (不影响收录判定, 入库后照常更新)

- 上交所 2021-07-23 前无逐笔委托: 委托类列此前只有深市; 市价委托类只有深市 (上证50 / 科创50 域无值)。
- 原始归档 41 天缺时段 (清单 `align/l2c_gap_days.csv`), 保留原值未置空 (SPEC §13.13, 用户 2026-11-28 批准入库时沿用默认)。
- 快照累计成交额 49 天归档缺陷已在第一层修复重建, 修后全量核对 104 列无档位变化 (中位最大变动 0.0008)。
- 涨跌停 / 阶段二收于最高 5 个 0/1 标记: 逐值复现, 但截面大量并列, 分组回测不可按排序解读。

## 5 逐因子一致度

| 因子 | 名称 | 来源 matrix | 变换 | 一致度 | 档位 | 别名 |
|---|---|---|---|---:|---|---|
| DER_ACTIVE_SELL_OPEN | 通联 DER ACTIVE_SELL_OPEN | ugreen_cn_eq_stock_h2lder_1d_active_sell_open | 日值 | 0.8021 | 近似 |  |
| DER_AMP_VOLATILITY | 通联 DER AMP_VOLATILITY | ugreen_cn_eq_stock_h2lder_1d_amp_volatility | 日值 | 0.9930 | 复现 |  |
| DER_APB_1D | 通联 DER APB_1D | ugreen_cn_eq_stock_h2lder_1d_apb_1d | 日值 | 0.9993 | 复现 |  |
| DER_ARPP_1D | 通联 DER ARPP_1D | ugreen_cn_eq_stock_h2lder_1d_arpp_1d | 日值 | 0.9994 | 复现 |  |
| DER_BCVP | 通联 DER BCVP | ugreen_cn_eq_stock_h2lder_1d_bcvp | 日值 | 1.0000 | 复现 |  |
| DER_BCVP15MIN | 通联 DER BCVP15MIN | ugreen_cn_eq_stock_h2lder_1d_bcvp15min | 日值 | 0.9667 | 复现 |  |
| DER_CLOSE_VOLUME_RATE | 通联 DER CLOSE_VOLUME_RATE | ugreen_cn_eq_stock_h2lder_1d_close_volume_rate | 日值 | 0.9959 | 复现 |  |
| DER_DP_NEG_DP_NEG_CORR | 通联 DER DP_NEG_DP_NEG_CORR | ugreen_cn_eq_stock_h2lder_1d_dp_neg_dp_neg_corr | 日值 | 0.8512 | 近似 |  |
| DER_DP_POS_DP_POS_CORR | 通联 DER DP_POS_DP_POS_CORR | ugreen_cn_eq_stock_h2lder_1d_dp_pos_dp_pos_corr | 日值 | 0.8915 | 近似 |  |
| DER_DV_NEG_DP_NEG_CORR | 通联 DER DV_NEG_DP_NEG_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_neg_corr | 日值 | 0.9464 | 近似 |  |
| DER_DV_NEG_DP_POS_CORR | 通联 DER DV_NEG_DP_POS_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_pos_corr | 日值 | 0.9459 | 近似 |  |
| DER_DV_NEG_DV_NEG_CORR | 通联 DER DV_NEG_DV_NEG_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_neg_corr | 日值 | 0.9504 | 复现 |  |
| DER_DV_NEG_DV_POS_CORR | 通联 DER DV_NEG_DV_POS_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_pos_corr | 日值 | 0.9874 | 复现 |  |
| DER_DV_NEG_V_CORR | 通联 DER DV_NEG_V_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_neg_v_corr | 日值 | 0.9829 | 复现 |  |
| DER_DV_POS_DP_NEG_CORR | 通联 DER DV_POS_DP_NEG_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_neg_corr | 日值 | 0.8511 | 近似 |  |
| DER_DV_POS_DP_POS_CORR | 通联 DER DV_POS_DP_POS_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_pos_corr | 日值 | 0.8663 | 近似 |  |
| DER_DV_POS_DV_NEG_CORR | 通联 DER DV_POS_DV_NEG_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_neg_corr | 日值 | 0.9217 | 近似 |  |
| DER_DV_POS_DV_POS_CORR | 通联 DER DV_POS_DV_POS_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_pos_corr | 日值 | 0.9500 | 复现 |  |
| DER_DV_POS_V_CORR | 通联 DER DV_POS_V_CORR | ugreen_cn_eq_stock_h2lder_1d_dv_pos_v_corr | 日值 | 0.9219 | 近似 |  |
| DER_ECV | 通联 DER ECV | ugreen_cn_eq_stock_h2lder_1d_ecv | 日值 | 0.9809 | 复现 |  |
| DER_IKURT_MIN | 通联 DER IKURT_MIN | ugreen_cn_eq_stock_h2lder_1d_ikurt_min | 日值 | 0.9166 | 近似 |  |
| DER_IMPROVED_REVERSE | 通联 DER IMPROVED_REVERSE | ugreen_cn_eq_stock_h2lder_1d_improved_reverse | 日值 | 0.9999 | 复现 |  |
| DER_INTRADAY_BETA | 通联 DER INTRADAY_BETA | ugreen_cn_eq_stock_h2lder_1d_intraday_beta | 日值 | 0.9294 | 近似 |  |
| DER_INTRADAY_CORR | 通联 DER INTRADAY_CORR | ugreen_cn_eq_stock_h2lder_1d_intraday_corr | 日值 | 0.9967 | 复现 |  |
| DER_INTRADAY_MOMENTUM | 通联 DER INTRADAY_MOMENTUM | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum | 日值 | 0.9996 | 复现 |  |
| DER_INTRADAY_MOMENTUM_0H | 通联 DER INTRADAY_MOMENTUM_0H | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_0h | 日值 | 0.9237 | 近似 |  |
| DER_INTRADAY_MOMENTUM_1H | 通联 DER INTRADAY_MOMENTUM_1H | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_1h | 日值 | 0.9787 | 复现 |  |
| DER_INTRADAY_MOMENTUM_2H | 通联 DER INTRADAY_MOMENTUM_2H | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_2h | 日值 | 1.0000 | 复现 |  |
| DER_INTRADAY_MOMENTUM_3H | 通联 DER INTRADAY_MOMENTUM_3H | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_3h | 日值 | 1.0000 | 复现 |  |
| DER_INTRADAY_MOMENTUM_4H | 通联 DER INTRADAY_MOMENTUM_4H | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_4h | 日值 | 0.9989 | 复现 |  |
| DER_ISKEW_MIN | 通联 DER ISKEW_MIN | ugreen_cn_eq_stock_h2lder_1d_iskew_min | 日值 | 0.8277 | 近似 |  |
| DER_IVOL_MIN | 通联 DER IVOL_MIN | ugreen_cn_eq_stock_h2lder_1d_ivol_min | 日值 | 0.9768 | 复现 |  |
| DER_MOM_L | 通联 DER MOM_L | ugreen_cn_eq_stock_h2lder_1d_mom_l | 日值 | 0.9336 | 近似 |  |
| DER_NCV | 通联 DER NCV | ugreen_cn_eq_stock_h2lder_1d_ncv | 日值 | 0.8417 | 近似 |  |
| DER_NCV_GE | 通联 DER NCV_GE | ugreen_cn_eq_stock_h2lder_1d_ncv_ge | 日值 | 0.9903 | 复现 |  |
| DER_NET_INFLOW_L_RATIO | 通联 DER NET_INFLOW_L_RATIO | ugreen_cn_eq_stock_h2lder_1d_net_inflow_l_ratio | 日值 | 0.9296 | 近似 |  |
| DER_OBCVP_ORI | 通联 DER OBCVP_ORI | ugreen_cn_eq_stock_h2lder_1d_obcvp_ori | 日值 | 0.9068 | 近似 |  |
| DER_OCVP | 通联 DER OCVP | ugreen_cn_eq_stock_h2lder_1d_ocvp | 日值 | 0.9671 | 复现 |  |
| DER_OPEN_VOLUME_RATE | 通联 DER OPEN_VOLUME_RATE | ugreen_cn_eq_stock_h2lder_1d_open_volume_rate | 日值 | 1.0000 | 复现 |  |
| DER_OVP | 通联 DER OVP | ugreen_cn_eq_stock_h2lder_1d_ovp | 日值 | 0.9679 | 复现 |  |
| DER_OV_INTRADAY_REVERSE | 通联 DER OV_INTRADAY_REVERSE | ugreen_cn_eq_stock_h2lder_1d_ov_intraday_reverse | 日值 | 0.8052 | 近似 |  |
| DER_PCV | 通联 DER PCV | ugreen_cn_eq_stock_h2lder_1d_pcv | 日值 | 0.8360 | 近似 |  |
| DER_PCV_GE | 通联 DER PCV_GE | ugreen_cn_eq_stock_h2lder_1d_pcv_ge | 日值 | 0.9901 | 复现 |  |
| DER_RET_AM | 通联 DER RET_AM | ugreen_cn_eq_stock_h2lder_1d_ret_am | 日值 | 1.0000 | 复现 |  |
| DER_RET_INTRADAY | 通联 DER RET_INTRADAY | ugreen_cn_eq_stock_h2lder_1d_ret_intraday | 日值 | 0.9862 | 复现 |  |
| DER_RET_PM | 通联 DER RET_PM | ugreen_cn_eq_stock_h2lder_1d_ret_pm | 日值 | 0.9998 | 复现 |  |
| DER_REVERSE_VOLUME | 通联 DER REVERSE_VOLUME | ugreen_cn_eq_stock_h2lder_1d_reverse_volume | 日值 | 0.9507 | 复现 |  |
| DER_REVERSE_VOLUME_CUT | 通联 DER REVERSE_VOLUME_CUT | ugreen_cn_eq_stock_h2lder_1d_reverse_volume_cut | 日值 | 0.8677 | 近似 |  |
| DER_RKURT | 通联 DER RKURT | ugreen_cn_eq_stock_h2lder_1d_rkurt | 日值 | 0.9272 | 近似 |  |
| DER_RSKEW | 通联 DER RSKEW | ugreen_cn_eq_stock_h2lder_1d_rskew | 日值 | 0.8736 | 近似 |  |
| DER_RVOL | 通联 DER RVOL | ugreen_cn_eq_stock_h2lder_1d_rvol | 日值 | 0.9853 | 复现 | DER_PROFIT_WAVE |
| DER_RV_CORR | 通联 DER RV_CORR | ugreen_cn_eq_stock_h2lder_1d_rv_corr | 日值 | 0.9648 | 复现 |  |
| DER_TCV | 通联 DER TCV | ugreen_cn_eq_stock_h2lder_1d_tcv | 日值 | 0.9912 | 复现 |  |
| DER_TCV_L | 通联 DER TCV_L | ugreen_cn_eq_stock_h2lder_1d_tcv_l | 日值 | 0.9949 | 复现 |  |
| DER_TRAJ_LIQ | 通联 DER TRAJ_LIQ | ugreen_cn_eq_stock_h2lder_1d_traj_liq | 日值 | 0.8596 | 近似 |  |
| DER_TRAJ_LIQ_1 | 通联 DER TRAJ_LIQ_1 | ugreen_cn_eq_stock_h2lder_1d_traj_liq_1 | 日值 | 0.9998 | 复现 |  |
| DER_TRKURT | 通联 DER TRKURT | ugreen_cn_eq_stock_h2lder_1d_trkurt | 日值 | 0.9924 | 复现 |  |
| DER_TRSKEW | 通联 DER TRSKEW | ugreen_cn_eq_stock_h2lder_1d_trskew | 日值 | 0.9530 | 复现 | DER_VSKEW |
| DER_TRVOL | 通联 DER TRVOL | ugreen_cn_eq_stock_h2lder_1d_trvol | 日值 | 0.9985 | 复现 |  |
| DER_TR_0H | 通联 DER TR_0H | ugreen_cn_eq_stock_h2lder_1d_tr_0h | 日值 | 0.9847 | 复现 |  |
| DER_TR_1H | 通联 DER TR_1H | ugreen_cn_eq_stock_h2lder_1d_tr_1h | 日值 | 0.9991 | 复现 |  |
| DER_TR_2H | 通联 DER TR_2H | ugreen_cn_eq_stock_h2lder_1d_tr_2h | 日值 | 0.9992 | 复现 |  |
| DER_TR_3H | 通联 DER TR_3H | ugreen_cn_eq_stock_h2lder_1d_tr_3h | 日值 | 0.9991 | 复现 |  |
| DER_TR_4H | 通联 DER TR_4H | ugreen_cn_eq_stock_h2lder_1d_tr_4h | 日值 | 0.9991 | 复现 |  |
| DER_TR_INTRADAY | 通联 DER TR_INTRADAY | ugreen_cn_eq_stock_h2lder_1d_tr_intraday | 日值 | 0.9991 | 复现 |  |
| DER_TR_YESTERDAY | 通联 DER TR_YESTERDAY | ugreen_cn_eq_stock_h2lder_1d_tr_yesterday | 日值 | 0.9988 | 复现 |  |
| DER_UP_VOL_RATIO | 通联 DER UP_VOL_RATIO | ugreen_cn_eq_stock_h2lder_1d_up_vol_ratio | 日值 | 0.9254 | 近似 | DER_DOWN_VOL_RATIO,DER_RSJ_RATIO |
| DER_VKURT | 通联 DER VKURT | ugreen_cn_eq_stock_h2lder_1d_vkurt | 日值 | 0.9953 | 复现 |  |
| DER_VOLUME_PEAK_COUNT | 通联 DER VOLUME_PEAK_COUNT | ugreen_cn_eq_stock_h2lder_1d_volume_peak_count | 日值 | 0.9567 | 复现 |  |
| DER_VOLUME_RATIO | 通联 DER VOLUME_RATIO | ugreen_cn_eq_stock_h2lder_1d_volume_ratio | 日值 | 1.0000 | 复现 |  |
| DER_VVOL | 通联 DER VVOL | ugreen_cn_eq_stock_h2lder_1d_vvol | 日值 | 0.9997 | 复现 |  |
| DER_VWAP_1D | 通联 DER VWAP_1D | ugreen_cn_eq_stock_h2lder_1d_vwap_1d | 日值 | 1.0000 | 复现 |  |
| DER_VWCE | 通联 DER VWCE | ugreen_cn_eq_stock_h2lder_1d_vwce | 日值 | 0.9906 | 复现 |  |
| DER_VWCR | 通联 DER VWCR | ugreen_cn_eq_stock_h2lder_1d_vwcr | 日值 | 0.9969 | 复现 |  |
| DER_VWCS | 通联 DER VWCS | ugreen_cn_eq_stock_h2lder_1d_vwcs | 日值 | 0.8441 | 近似 |  |
| DER_VWPIN | 通联 DER VWPIN | ugreen_cn_eq_stock_h2lder_1d_vwpin | 日值 | 0.9271 | 近似 |  |
| DER_VWTE | 通联 DER VWTE | ugreen_cn_eq_stock_h2lder_1d_vwte | 日值 | 0.9984 | 复现 |  |
| AMP_STD | 振幅波动 | ugreen_cn_eq_stock_h2lder_1d_amp_volatility | std 20 日 | 0.9690 | 复现 |  |
| AOVP_5MIN_10D | 开盘后5min成交量占比 | ugreen_cn_eq_stock_h2lder_1d_d_aovp5 | mean 10 日 | 1.0000 | 复现 |  |
| APD_STD | 成交笔数波动 | ugreen_cn_eq_stock_h2lder_1d_d_n_sd | cv 20 日 | 0.9967 | 复现 |  |
| ARPP | 基于时间尺度度量的日内买卖压 | ugreen_cn_eq_stock_h2lder_1d_arpp_1d | mean 20 日 | 0.9936 | 复现 |  |
| BCVP_15MIN | 收盘前15min成交量占比 | ugreen_cn_eq_stock_h2lder_1d_bcvp15min | mean 20 日 | 0.9697 | 复现 |  |
| BCVP_5MIN | 收盘前5min成交量占比 | ugreen_cn_eq_stock_h2lder_1d_bcvp | mean 20 日 | 0.9818 | 复现 |  |
| BUY_ILLIQ | 买单非流动性 | ugreen_cn_eq_stock_h2lder_1d_d_amihud | mean 40 日 | 0.9380 | 近似 | SELL_ILLIQ |
| CDPP | 价格单差分相关合成 | ugreen_cn_eq_stock_h2lder_1d_dp_pos_p_corr | diffmean 20 日 | 0.8628 | 近似 |  |
| CORR_VPL | 大成交量下量价相关性 | ugreen_cn_eq_stock_h2lder_1d_d_corr_vpl | mean 20 日 | 0.8691 | 近似 |  |
| DDP | 分钟加权上行波动占比 | ugreen_cn_eq_stock_h2lder_1d_vwap_1d | mean 20 日 | 0.8767 | 近似 |  |
| DPN_DPN_CORR | 价格双差分同负相关 | ugreen_cn_eq_stock_h2lder_1d_dp_neg_dp_neg_corr | mean 20 日 | 0.8543 | 近似 |  |
| DPP_DPP_CORR | 价格双差分同正相关 | ugreen_cn_eq_stock_h2lder_1d_dp_pos_dp_pos_corr | mean 20 日 | 0.8686 | 近似 |  |
| DVN_DPN_CORR | 先量后价双差分同负相关 | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_neg_corr | mean 20 日 | 0.9620 | 复现 | CDVDP_V |
| DVN_DPP_CORR | 先量后价双差分负正相关 | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dp_pos_corr | mean 20 日 | 0.9537 | 复现 |  |
| DVN_DVN_CORR | 成交量双差分同负相关 | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_neg_corr | mean 20 日 | 0.9600 | 复现 |  |
| DVN_DVP_CORR | 成交量双差分负正相关 | ugreen_cn_eq_stock_h2lder_1d_dv_neg_dv_pos_corr | mean 20 日 | 0.9915 | 复现 |  |
| DVN_V_CORR | 成交量单差分负相关 | ugreen_cn_eq_stock_h2lder_1d_dv_neg_v_corr | mean 20 日 | 0.9939 | 复现 | CDVV |
| DVP_DPN_CORR | 先量后价双差分正负相关 | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_neg_corr | mean 20 日 | 0.8799 | 近似 |  |
| DVP_DPP_CORR | 先量后价双差分同正相关 | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dp_pos_corr | mean 20 日 | 0.8630 | 近似 |  |
| DVP_DVN_CORR | 成交量双差分正负相关 | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_neg_corr | mean 20 日 | 0.9718 | 复现 |  |
| DVP_DVP_CORR | 成交量双差分同正相关 | ugreen_cn_eq_stock_h2lder_1d_dv_pos_dv_pos_corr | mean 20 日 | 0.9577 | 复现 |  |
| DVP_V_CORR | 成交量单差分正相关 | ugreen_cn_eq_stock_h2lder_1d_dv_pos_v_corr | mean 20 日 | 0.9581 | 复现 | CDVDV |
| GMM_MEAN | 分钟收益率短期跳价均值 | ugreen_cn_eq_stock_h2lder_1d_d_r_mean | mean 20 日 | 0.9540 | 复现 | GMM_DMEAN |
| ILLIQ | K线最短路径非流动性 | ugreen_cn_eq_stock_h2lder_1d_traj_liq_1 | mean 20 日 | 0.8744 | 近似 | MCI_B,MCI_A |
| INT_RET | 日内收益 | ugreen_cn_eq_stock_h2lder_1d_ret_intraday | mean 20 日 | 0.9778 | 复现 |  |
| INT_RET_1H | 第1小时收益率 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_1h | mean 20 日 | 0.9702 | 复现 |  |
| INT_RET_2H | 第2小时收益率 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_2h | mean 20 日 | 0.9927 | 复现 |  |
| INT_RET_3H | 第3小时收益率 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_3h | mean 20 日 | 0.9933 | 复现 |  |
| INT_RET_4H | 第4小时收益率 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_4h | mean 20 日 | 0.9914 | 复现 |  |
| INT_RET_DE1 | 剥离开盘30分钟的收益 | ugreen_cn_eq_stock_h2lder_1d_improved_reverse | mean 20 日 | 0.9943 | 复现 | REV_ENHANCE |
| MILD_RET_1H | 早盘温和收益 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_1h | std 20 日 | 0.8052 | 近似 |  |
| MINTVAL_MTE | 主力交易情绪 | ugreen_cn_eq_stock_h2lder_1d_d_mte | mean 20 日 | 0.9741 | 复现 |  |
| MINTVAL_MTS | 主力交易强度 | ugreen_cn_eq_stock_h2lder_1d_d_mts | mean 20 日 | 0.9636 | 复现 |  |
| MINTVAL_QUA | 分钟平均交易额分位数 | ugreen_cn_eq_stock_h2lder_1d_d_apt_q50_mean | mean 20 日 | 0.8765 | 近似 |  |
| MIN_BETA | 日内BETA | ugreen_cn_eq_stock_h2lder_1d_intraday_beta | mean 20 日 | 0.9824 | 复现 |  |
| MIN_IRET_KURT_STD | 分钟特质收益峰度稳定性 | ugreen_cn_eq_stock_h2lder_1d_rkurt | std 20 日 | 0.9076 | 近似 | MIN_RET_KURT_STD |
| MIN_IRET_SKEW_AVE | 分钟特质收益偏度 | ugreen_cn_eq_stock_h2lder_1d_d_iskew_co | mean 20 日 | 0.8647 | 近似 |  |
| MIN_IRET_SKEW_STD | 分钟特质收益偏度稳定性 | ugreen_cn_eq_stock_h2lder_1d_ikurt_min | std 20 日 | 0.9002 | 近似 |  |
| MIN_RET_KURT_AVE | 分钟收益峰度 | ugreen_cn_eq_stock_h2lder_1d_rkurt | mean 20 日 | 0.9647 | 复现 | MIN_IRET_KURT_AVE |
| MIN_RET_SKEW_AVE | 分钟收益偏度 | ugreen_cn_eq_stock_h2lder_1d_rskew | mean 20 日 | 0.8481 | 近似 |  |
| MIN_RET_SKEW_STD | 分钟收益偏度稳定性 | ugreen_cn_eq_stock_h2lder_1d_iskew_min | std 20 日 | 0.8917 | 近似 |  |
| MIN_RET_STD_AVE | 分钟收益标准差 | ugreen_cn_eq_stock_h2lder_1d_profit_wave | mean 20 日 | 0.9947 | 复现 | MIN_IRET_STD_AVE |
| MIN_RET_STD_STD | 分钟收益方差稳定性 | ugreen_cn_eq_stock_h2lder_1d_ivol_min | std 20 日 | 0.9685 | 复现 | MIN_IRET_STD_STD |
| MIN_VOL_KURT_AVE | 分钟换手率峰度 | ugreen_cn_eq_stock_h2lder_1d_trkurt | mean 20 日 | 0.9866 | 复现 |  |
| MIN_VOL_SKEW_AVE | 分钟换手率偏度 | ugreen_cn_eq_stock_h2lder_1d_trskew | mean 20 日 | 0.9373 | 近似 |  |
| MIN_VOL_SKEW_STD | 分钟换手率偏度稳定性 | ugreen_cn_eq_stock_h2lder_1d_trskew | std 20 日 | 0.8874 | 近似 |  |
| MIN_VOL_STD_AVE | 分钟换手率标准差 | ugreen_cn_eq_stock_h2lder_1d_trvol | mean 20 日 | 0.9981 | 复现 |  |
| MIN_VOL_STD_STD | 分钟换手率方差稳定性 | ugreen_cn_eq_stock_h2lder_1d_trvol | std 20 日 | 0.9902 | 复现 |  |
| MOM_L | 大单驱动涨幅 | ugreen_cn_eq_stock_h2lder_1d_mom_l | mean 20 日 | 0.9456 | 近似 |  |
| MOVP | 上午&下午开盘30分钟成交量比值 | ugreen_cn_eq_stock_h2lder_1d_volume_ratio | mean 20 日 | 0.9735 | 复现 |  |
| NCV | 一致卖出成交占比 | ugreen_cn_eq_stock_h2lder_1d_ncv_ge | mean 20 日 | 0.9960 | 复现 |  |
| NET_INFLOW_L_RATIO | 大单资金净流入率 | ugreen_cn_eq_stock_h2lder_1d_net_inflow_l_ratio | mean 20 日 | 0.9353 | 近似 |  |
| OCVP | 集合竞价成交量占比 | ugreen_cn_eq_stock_h2lder_1d_ocvp | mean 20 日 | 0.9365 | 近似 |  |
| OC_BCVP | 日内交易首尾成交量占比 | ugreen_cn_eq_stock_h2lder_1d_obcvp_ori | mean 20 日 | 0.9158 | 近似 |  |
| OVP | 隔夜与午盘收益差 | ugreen_cn_eq_stock_h2lder_1d_ovp | mean 20 日 | 0.9491 | 近似 |  |
| PCV | 一致买入成交占比 | ugreen_cn_eq_stock_h2lder_1d_pcv_ge | mean 20 日 | 0.9956 | 复现 | TCV |
| PV_CORR | 日内价格与成交量的相关性 | ugreen_cn_eq_stock_h2lder_1d_intraday_corr | mean 20 日 | 0.9932 | 复现 |  |
| RET_OV | 隔夜收益率 | ugreen_cn_eq_stock_h2lder_1d_intraday_momentum_0h | mean 20 日 | 0.8989 | 近似 |  |
| RET_VOL_C | 成交量高频切割反转 | ugreen_cn_eq_stock_h2lder_1d_d_rvolc | mean 20 日 | 0.9799 | 复现 |  |
| RET_VOL_W | 成交量加权反转 | ugreen_cn_eq_stock_h2lder_1d_reverse_volume | mean 20 日 | 0.9412 | 近似 |  |
| RV_CORR | 涨跌幅与成交量的相关性 | ugreen_cn_eq_stock_h2lder_1d_rv_corr | mean 20 日 | 0.9653 | 复现 |  |
| TR_0H | 隔夜流通换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_0h | mean 20 日 | 0.9866 | 复现 |  |
| TR_1H | 第1小时流通换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_1h | mean 20 日 | 0.9985 | 复现 |  |
| TR_2H | 第2小时流通换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_2h | mean 20 日 | 0.9983 | 复现 |  |
| TR_3H | 第3小时流通换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_3h | mean 20 日 | 0.9981 | 复现 |  |
| TR_4H | 第4小时流通换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_4h | mean 20 日 | 0.9983 | 复现 |  |
| TR_PURE_0H | 隔夜纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_0h | cslogres 20 日 | 0.9411 | 近似 |  |
| TR_PURE_1H | 第1小时纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_1h | cslogres 20 日 | 0.9694 | 复现 |  |
| TR_PURE_2H | 第2小时纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_2h | cslogres 20 日 | 0.9841 | 复现 |  |
| TR_PURE_3H | 第3小时纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_3h | cslogres 20 日 | 0.9939 | 复现 |  |
| TR_PURE_4H | 第4小时纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_4h | cslogres 20 日 | 0.9410 | 近似 |  |
| TR_PURE_REFORM | 结构化纯净换手率 | ugreen_cn_eq_stock_h2lder_1d_tr_2h | cslogres_reform 20 日 | 0.9706 | 复现 |  |
| UPP | 分钟加权上行波动率 | ugreen_cn_eq_stock_h2lder_1d_d_upp | mean 20 日 | 0.9540 | 复现 |  |
| UP_VOL_RATIO | 分钟上行波动占比 | ugreen_cn_eq_stock_h2lder_1d_rsj_ratio | mean 20 日 | 0.9245 | 近似 | RSJ_RATIO |
| VAR_RATIO | 不同期限成交量方差比 | ugreen_cn_eq_stock_h2lder_1d_d_vr30 | mean 20 日 | 0.9291 | 近似 |  |
| VOLL | 大成交量下波动率 | ugreen_cn_eq_stock_h2lder_1d_d_voll | mean 20 日 | 0.9450 | 近似 |  |
| VPC_STD | 成交量波峰计数稳定性 | ugreen_cn_eq_stock_h2lder_1d_volume_peak_count | std 20 日 | 0.9001 | 近似 |  |
| VWCE | 单位成交额熵 | ugreen_cn_eq_stock_h2lder_1d_vwte | mean 20 日 | 0.9922 | 复现 |  |
| VWCR | 加权收盘价比 | ugreen_cn_eq_stock_h2lder_1d_vwcr | mean 20 日 | 0.9940 | 复现 |  |
| DER_ACT | 通联 DER ACT | ugreen_cn_eq_stock_tlder_1d_act | 日值 | 0.9670 | 复现 |  |
| DER_ACTIVE_BUY_RATIO_INTRA | 通联 DER ACTIVE_BUY_RATIO_INTRA | ugreen_cn_eq_stock_tlder_1d_active_buy_ratio_intra | 日值 | 0.9976 | 复现 |  |
| DER_ACTIVE_NET_BUY_INT_INTRA | 通联 DER ACTIVE_NET_BUY_INT_INTRA | ugreen_cn_eq_stock_tlder_1d_active_net_buy_int_intra | 日值 | 0.9570 | 复现 |  |
| DER_ACTIVE_NET_BUY_INT_OPEN | 通联 DER ACTIVE_NET_BUY_INT_OPEN | ugreen_cn_eq_stock_tlder_1d_active_net_buy_int_open | 日值 | 0.9547 | 复现 |  |
| DER_APT_EIGHTY | 通联 DER APT_EIGHTY | ugreen_cn_eq_stock_tlder_1d_apt_eighty | 日值 | 0.9607 | 复现 |  |
| DER_BB_SB_BS_LS | 通联 DER BB_SB_BS_LS | ugreen_cn_eq_stock_tlder_1d_bb_sb_bs_ls | 日值 | 0.9870 | 复现 |  |
| DER_BB_SB_BS_SS | 通联 DER BB_SB_BS_SS | ugreen_cn_eq_stock_tlder_1d_bb_sb_bs_ss | 日值 | 0.9870 | 复现 |  |
| DER_BB_SB_SS_LS | 通联 DER BB_SB_SS_LS | ugreen_cn_eq_stock_tlder_1d_bb_sb_ss_ls | 日值 | 0.9768 | 复现 |  |
| DER_BEHAVIOR_SENTIMENT | 通联 DER BEHAVIOR_SENTIMENT | ugreen_cn_eq_stock_tlder_1d_behavior_sentiment | 日值 | 0.9932 | 复现 |  |
| DER_BIGBUY_1P0_AFO | 通联 DER BIGBUY_1P0_AFO | ugreen_cn_eq_stock_tlder_1d_bigbuy_1p0_afo | 日值 | 0.9973 | 复现 |  |
| DER_BIGBUY_BIGSELL_1P0 | 通联 DER BIGBUY_BIGSELL_1P0 | ugreen_cn_eq_stock_tlder_1d_bigbuy_bigsell_1p0 | 日值 | 0.9982 | 复现 |  |
| DER_BIG_B_BIG_S_1P0_AFO | 通联 DER BIG_B_BIG_S_1P0_AFO | ugreen_cn_eq_stock_tlder_1d_big_b_big_s_1p0_afo | 日值 | 0.9973 | 复现 |  |
| DER_BIG_B_BIG_S_1P0_BFC | 通联 DER BIG_B_BIG_S_1P0_BFC | ugreen_cn_eq_stock_tlder_1d_big_b_big_s_1p0_bfc | 日值 | 0.9909 | 复现 |  |
| DER_BUYSELL_SHEET | 通联 DER BUYSELL_SHEET | ugreen_cn_eq_stock_tlder_1d_buysell_sheet | 日值 | 0.8997 | 近似 |  |
| DER_BUY_CONCENTRATE | 通联 DER BUY_CONCENTRATE | ugreen_cn_eq_stock_tlder_1d_buy_concentrate | 日值 | 0.9683 | 复现 |  |
| DER_BUY_NUMBER | 通联 DER BUY_NUMBER | ugreen_cn_eq_stock_tlder_1d_buy_number | 日值 | 0.9999 | 复现 |  |
| DER_BUY_RATIO_L | 通联 DER BUY_RATIO_L | ugreen_cn_eq_stock_tlder_1d_buy_ratio_l | 日值 | 0.8641 | 近似 |  |
| DER_BUY_RATIO_L_TRANS_O | 通联 DER BUY_RATIO_L_TRANS_O | ugreen_cn_eq_stock_tlder_1d_buy_ratio_l_trans_o | 日值 | 0.9857 | 复现 |  |
| DER_BUY_T_OR_CP | 通联 DER BUY_T_OR_CP | ugreen_cn_eq_stock_tlder_1d_buy_t_or_cp | 日值 | 1.0000 | 复现 |  |
| DER_BUY_T_OR_OP1 | 通联 DER BUY_T_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_buy_t_or_op1 | 日值 | 1.0000 | 复现 |  |
| DER_BUY_T_OR_OP2 | 通联 DER BUY_T_OR_OP2 | ugreen_cn_eq_stock_tlder_1d_buy_t_or_op2 | 日值 | 1.0000 | 复现 |  |
| DER_BUY_W_OR_OP1 | 通联 DER BUY_W_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_buy_w_or_op1 | 日值 | 1.0000 | 复现 |  |
| DER_CPQSI | 通联 DER CPQSI | ugreen_cn_eq_stock_tlder_1d_cpqsi | 日值 | 0.9445 | 近似 |  |
| DER_DEAL_AMOUNT_VOL | 通联 DER DEAL_AMOUNT_VOL | ugreen_cn_eq_stock_tlder_1d_deal_amount_vol | 日值 | 0.8626 | 近似 |  |
| DER_DOWN_LIMIT | 通联 DER DOWN_LIMIT | ugreen_cn_eq_stock_tlder_1d_down_limit | 日值 | 1.0000 | 复现 |  |
| DER_EARLY_BUY_SELL_RATIO | 通联 DER EARLY_BUY_SELL_RATIO | ugreen_cn_eq_stock_tlder_1d_early_buy_sell_ratio | 日值 | 1.0000 | 复现 |  |
| DER_INTENT_INT_OPEN | 通联 DER INTENT_INT_OPEN | ugreen_cn_eq_stock_tlder_1d_intent_int_open | 日值 | 0.9016 | 近似 |  |
| DER_INTENT_RATIO_OPEN | 通联 DER INTENT_RATIO_OPEN | ugreen_cn_eq_stock_tlder_1d_intent_ratio_open | 日值 | 0.9636 | 复现 |  |
| DER_JUMP_RET | 通联 DER JUMP_RET | ugreen_cn_eq_stock_tlder_1d_jump_ret | 日值 | 0.8026 | 近似 |  |
| DER_LAST_HALF_MINUTE_RET | 通联 DER LAST_HALF_MINUTE_RET | ugreen_cn_eq_stock_tlder_1d_last_half_minute_ret | 日值 | 0.8885 | 近似 |  |
| DER_LAST_MINUTE_RET | 通联 DER LAST_MINUTE_RET | ugreen_cn_eq_stock_tlder_1d_last_minute_ret | 日值 | 0.9107 | 近似 |  |
| DER_LAST_QUARTER_MINUTE_RET | 通联 DER LAST_QUARTER_MINUTE_RET | ugreen_cn_eq_stock_tlder_1d_last_quarter_minute_ret | 日值 | 0.8759 | 近似 |  |
| DER_LIMIT_BUY_LIMIT_OR | 通联 DER LIMIT_BUY_LIMIT_OR | ugreen_cn_eq_stock_tlder_1d_limit_buy_limit_or | 日值 | 1.0000 | 复现 |  |
| DER_LMS | 通联 DER LMS | ugreen_cn_eq_stock_tlder_1d_lms | 日值 | 0.9831 | 复现 |  |
| DER_L_ACT | 通联 DER L_ACT | ugreen_cn_eq_stock_tlder_1d_l_act | 日值 | 0.9741 | 复现 |  |
| DER_L_ORDER_RATIO | 通联 DER L_ORDER_RATIO | ugreen_cn_eq_stock_tlder_1d_l_order_ratio | 日值 | 0.9907 | 复现 |  |
| DER_MARKET_BUY_MARKET_OR | 通联 DER MARKET_BUY_MARKET_OR | ugreen_cn_eq_stock_tlder_1d_market_buy_market_or | 日值 | 0.9697 | 复现 |  |
| DER_MARKET_B_LIMIT_B_OR | 通联 DER MARKET_B_LIMIT_B_OR | ugreen_cn_eq_stock_tlder_1d_market_b_limit_b_or | 日值 | 0.9768 | 复现 |  |
| DER_MARKET_B_LIMIT_S_OR | 通联 DER MARKET_B_LIMIT_S_OR | ugreen_cn_eq_stock_tlder_1d_market_b_limit_s_or | 日值 | 0.9785 | 复现 |  |
| DER_MARKET_LIMIT_OR | 通联 DER MARKET_LIMIT_OR | ugreen_cn_eq_stock_tlder_1d_market_limit_or | 日值 | 0.9852 | 复现 |  |
| DER_MARKET_OR | 通联 DER MARKET_OR | ugreen_cn_eq_stock_tlder_1d_market_or | 日值 | 0.9851 | 复现 |  |
| DER_MARKET_S_LIMIT_B_OR | 通联 DER MARKET_S_LIMIT_B_OR | ugreen_cn_eq_stock_tlder_1d_market_s_limit_b_or | 日值 | 0.9863 | 复现 |  |
| DER_MARKET_S_LIMIT_S_OR | 通联 DER MARKET_S_LIMIT_S_OR | ugreen_cn_eq_stock_tlder_1d_market_s_limit_s_or | 日值 | 0.9857 | 复现 |  |
| DER_M_ACT | 通联 DER M_ACT | ugreen_cn_eq_stock_tlder_1d_m_act | 日值 | 0.9899 | 复现 |  |
| DER_M_ORDER_RATIO | 通联 DER M_ORDER_RATIO | ugreen_cn_eq_stock_tlder_1d_m_order_ratio | 日值 | 0.9899 | 复现 |  |
| DER_NET_ACTIVE_INT_OPEN | 通联 DER NET_ACTIVE_INT_OPEN | ugreen_cn_eq_stock_tlder_1d_net_active_int_open | 日值 | 0.9549 | 复现 |  |
| DER_NET_BUY_RATIO_L | 通联 DER NET_BUY_RATIO_L | ugreen_cn_eq_stock_tlder_1d_net_buy_ratio_l | 日值 | 0.8640 | 近似 |  |
| DER_NET_INFLOW_L_RATIO_L | 通联 DER NET_INFLOW_L_RATIO_L | ugreen_cn_eq_stock_tlder_1d_net_inflow_l_ratio_l | 日值 | 0.8511 | 近似 |  |
| DER_OIR | 通联 DER OIR | ugreen_cn_eq_stock_tlder_1d_oir | 日值 | 0.9778 | 复现 | DER_SPREAD_DATE,DER_MCI_IMB |
| DER_ORDER_CONCENTRATE | 通联 DER ORDER_CONCENTRATE | ugreen_cn_eq_stock_tlder_1d_order_concentrate | 日值 | 0.9725 | 复现 |  |
| DER_ORDER_ISLAND_BUY_MU | 通联 DER ORDER_ISLAND_BUY_MU | ugreen_cn_eq_stock_tlder_1d_order_island_buy_mu | 日值 | 1.0000 | 复现 |  |
| DER_ORDER_ISLAND_BUY_SD | 通联 DER ORDER_ISLAND_BUY_SD | ugreen_cn_eq_stock_tlder_1d_order_island_buy_sd | 日值 | 0.9998 | 复现 |  |
| DER_ORDER_ISLAND_SELL_MU | 通联 DER ORDER_ISLAND_SELL_MU | ugreen_cn_eq_stock_tlder_1d_order_island_sell_mu | 日值 | 0.9999 | 复现 |  |
| DER_ORDER_ISLAND_SELL_SD | 通联 DER ORDER_ISLAND_SELL_SD | ugreen_cn_eq_stock_tlder_1d_order_island_sell_sd | 日值 | 0.9999 | 复现 |  |
| DER_ORDER_RATIO_L | 通联 DER ORDER_RATIO_L | ugreen_cn_eq_stock_tlder_1d_order_ratio_l | 日值 | 0.8410 | 近似 |  |
| DER_OVERNIGHT_RET | 通联 DER OVERNIGHT_RET | ugreen_cn_eq_stock_tlder_1d_overnight_ret | 日值 | 0.9731 | 复现 |  |
| DER_PRESSURE | 通联 DER PRESSURE | ugreen_cn_eq_stock_tlder_1d_pressure | 日值 | 0.9609 | 复现 |  |
| DER_PRSI | 通联 DER PRSI | ugreen_cn_eq_stock_tlder_1d_prsi | 日值 | 0.9971 | 复现 |  |
| DER_RL_OBC_ORDER_RATIO | 通联 DER RL_OBC_ORDER_RATIO | ugreen_cn_eq_stock_tlder_1d_rl_obc_order_ratio | 日值 | 0.9528 | 复现 |  |
| DER_SB_SB_BS_LS_BFC | 通联 DER SB_SB_BS_LS_BFC | ugreen_cn_eq_stock_tlder_1d_sb_sb_bs_ls_bfc | 日值 | 0.9887 | 复现 |  |
| DER_SB_SB_SS_LS | 通联 DER SB_SB_SS_LS | ugreen_cn_eq_stock_tlder_1d_sb_sb_ss_ls | 日值 | 0.9860 | 复现 |  |
| DER_SELL_ACTIVE_RATE | 通联 DER SELL_ACTIVE_RATE | ugreen_cn_eq_stock_tlder_1d_buy_active_rate | 日值 | 0.9978 | 复现 | DER_BUY_ACTIVE_RATE |
| DER_SELL_CONCENTRATE | 通联 DER SELL_CONCENTRATE | ugreen_cn_eq_stock_tlder_1d_sell_concentrate | 日值 | 0.9671 | 复现 |  |
| DER_SELL_NUMBER | 通联 DER SELL_NUMBER | ugreen_cn_eq_stock_tlder_1d_sell_number | 日值 | 0.9999 | 复现 |  |
| DER_SELL_PLUS_BUY | 通联 DER SELL_PLUS_BUY | ugreen_cn_eq_stock_tlder_1d_sell_plus_buy | 日值 | 1.0000 | 复现 |  |
| DER_SELL_RATIO_L | 通联 DER SELL_RATIO_L | ugreen_cn_eq_stock_tlder_1d_sell_ratio_l | 日值 | 0.8644 | 近似 |  |
| DER_SELL_SUB_BUY | 通联 DER SELL_SUB_BUY | ugreen_cn_eq_stock_tlder_1d_sell_sub_buy | 日值 | 0.9996 | 复现 |  |
| DER_SELL_T_OR_CP | 通联 DER SELL_T_OR_CP | ugreen_cn_eq_stock_tlder_1d_sell_t_or_cp | 日值 | 1.0000 | 复现 |  |
| DER_SELL_T_OR_OP1 | 通联 DER SELL_T_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_sell_t_or_op1 | 日值 | 1.0000 | 复现 |  |
| DER_SELL_T_OR_OP2 | 通联 DER SELL_T_OR_OP2 | ugreen_cn_eq_stock_tlder_1d_sell_t_or_op2 | 日值 | 1.0000 | 复现 |  |
| DER_SELL_W_OR_OP1 | 通联 DER SELL_W_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_sell_w_or_op1 | 日值 | 1.0000 | 复现 |  |
| DER_SHORT_B_LONG_S_1P0 | 通联 DER SHORT_B_LONG_S_1P0 | ugreen_cn_eq_stock_tlder_1d_short_b_long_s_1p0 | 日值 | 0.9861 | 复现 |  |
| DER_STAGE_ONE_COMMISSION | 通联 DER STAGE_ONE_COMMISSION | ugreen_cn_eq_stock_tlder_1d_stage_one_commission | 日值 | 0.8339 | 近似 |  |
| DER_STAGE_ONE_DOWN_LIMIT | 通联 DER STAGE_ONE_DOWN_LIMIT | ugreen_cn_eq_stock_tlder_1d_stage_one_down_limit | 日值 | 0.9994 | 复现 |  |
| DER_STAGE_ONE_RET | 通联 DER STAGE_ONE_RET | ugreen_cn_eq_stock_tlder_1d_stage_one_ret | 日值 | 0.9934 | 复现 |  |
| DER_STAGE_ONE_UP_LIMIT | 通联 DER STAGE_ONE_UP_LIMIT | ugreen_cn_eq_stock_tlder_1d_stage_one_up_limit | 日值 | 0.9987 | 复现 |  |
| DER_STAGE_TWO_CLOSE | 通联 DER STAGE_TWO_CLOSE | ugreen_cn_eq_stock_tlder_1d_stage_two_close | 日值 | 1.0000 | 复现 |  |
| DER_STAGE_TWO_COMMISSION | 通联 DER STAGE_TWO_COMMISSION | ugreen_cn_eq_stock_tlder_1d_stage_two_commission | 日值 | 0.8130 | 近似 |  |
| DER_STAGE_TWO_LAST_UP | 通联 DER STAGE_TWO_LAST_UP | ugreen_cn_eq_stock_tlder_1d_stage_two_last_up | 日值 | 0.8339 | 近似 |  |
| DER_STAGE_TWO_LEAVE_RATIO | 通联 DER STAGE_TWO_LEAVE_RATIO | ugreen_cn_eq_stock_tlder_1d_stage_two_leave_ratio | 日值 | 0.9855 | 复现 |  |
| DER_STAGE_TWO_RET | 通联 DER STAGE_TWO_RET | ugreen_cn_eq_stock_tlder_1d_stage_two_ret | 日值 | 0.9156 | 近似 |  |
| DER_S_ACT | 通联 DER S_ACT | ugreen_cn_eq_stock_tlder_1d_s_act | 日值 | 0.9973 | 复现 |  |
| DER_S_ORDER_RATIO | 通联 DER S_ORDER_RATIO | ugreen_cn_eq_stock_tlder_1d_s_order_ratio | 日值 | 0.9949 | 复现 |  |
| DER_TOX | 通联 DER TOX | ugreen_cn_eq_stock_tlder_1d_tox | 日值 | 0.9277 | 近似 |  |
| DER_TRADE_CBUY_RATIO | 通联 DER TRADE_CBUY_RATIO | ugreen_cn_eq_stock_tlder_1d_trade_cbuy_ratio | 日值 | 1.0000 | 复现 |  |
| DER_TRADE_CRATIO | 通联 DER TRADE_CRATIO | ugreen_cn_eq_stock_tlder_1d_trade_cratio | 日值 | 1.0000 | 复现 |  |
| DER_TRADE_CSELL_RATIO | 通联 DER TRADE_CSELL_RATIO | ugreen_cn_eq_stock_tlder_1d_trade_csell_ratio | 日值 | 1.0000 | 复现 |  |
| DER_TRADE_IMB_FOLLOW | 通联 DER TRADE_IMB_FOLLOW | ugreen_cn_eq_stock_tlder_1d_trade_imb_follow | 日值 | 0.9570 | 复现 |  |
| DER_TRADE_IMB_ISOLATE | 通联 DER TRADE_IMB_ISOLATE | ugreen_cn_eq_stock_tlder_1d_trade_imb_isolate | 日值 | 0.9815 | 复现 |  |
| DER_T_OR_CP | 通联 DER T_OR_CP | ugreen_cn_eq_stock_tlder_1d_t_or_cp | 日值 | 1.0000 | 复现 |  |
| DER_T_OR_OP1 | 通联 DER T_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_t_or_op1 | 日值 | 1.0000 | 复现 |  |
| DER_T_OR_OP2 | 通联 DER T_OR_OP2 | ugreen_cn_eq_stock_tlder_1d_t_or_op2 | 日值 | 1.0000 | 复现 |  |
| DER_UP_LIMIT | 通联 DER UP_LIMIT | ugreen_cn_eq_stock_tlder_1d_up_limit | 日值 | 0.9992 | 复现 |  |
| DER_VOI | 通联 DER VOI | ugreen_cn_eq_stock_tlder_1d_voi | 日值 | 0.8947 | 近似 |  |
| DER_VOLUME_RATIO_AUCTION | 通联 DER VOLUME_RATIO_AUCTION | ugreen_cn_eq_stock_tlder_1d_volume_ratio_auction | 日值 | 0.9508 | 复现 |  |
| DER_WEIGHTED_PRICE | 通联 DER WEIGHTED_PRICE | ugreen_cn_eq_stock_tlder_1d_weighted_price | 日值 | 1.0000 | 复现 |  |
| DER_W_OR_OP1 | 通联 DER W_OR_OP1 | ugreen_cn_eq_stock_tlder_1d_w_or_op1 | 日值 | 1.0000 | 复现 | DER_AUCTION_CANCEL_RATIO |
| DER_XLS_ORDER_RATIO | 通联 DER XLS_ORDER_RATIO | ugreen_cn_eq_stock_tlder_1d_xls_order_ratio | 日值 | 0.9931 | 复现 |  |
| DER_X_ACT | 通联 DER X_ACT | ugreen_cn_eq_stock_tlder_1d_x_act | 日值 | 0.9357 | 近似 |  |

## 6 逐笔 / 快照 / 竞价类全量核对明细 (195 个真值日)

| 列 | 中位 | 最低 | 天数 | 覆盖率 |
|---|---:|---:|---:|---:|
| ACT | 0.9670 | 0.8916 | 195 | 1.000 |
| ACTIVE_BUY_RATIO_INTRA | 0.9976 | 0.9958 | 195 | 1.000 |
| ACTIVE_NET_BUY_INT_INTRA | 0.9570 | 0.7235 | 195 | 0.999 |
| ACTIVE_NET_BUY_INT_OPEN | 0.9547 | 0.8322 | 195 | 1.000 |
| APT_EIGHTY | 0.9607 | 0.9072 | 195 | 1.000 |
| AUCTION_CANCEL_RATIO | 1.0000 | 0.9997 | 195 | 0.883 |
| BB_SB_BS_LS | 0.9870 | 0.9369 | 195 | 1.000 |
| BB_SB_BS_SS | 0.9870 | 0.9010 | 195 | 1.000 |
| BB_SB_SS_LS | 0.9768 | 0.9509 | 195 | 1.000 |
| BEHAVIOR_SENTIMENT | 0.9932 | 0.9268 | 195 | 1.000 |
| BIGBUY_1P0_AFO | 0.9973 | 0.9895 | 195 | 1.000 |
| BIGBUY_BIGSELL_1P0 | 0.9982 | 0.9942 | 195 | 1.000 |
| BIG_B_BIG_S_1P0_AFO | 0.9973 | 0.9919 | 195 | 1.000 |
| BIG_B_BIG_S_1P0_BFC | 0.9909 | 0.9781 | 195 | 1.000 |
| BUYSELL_SHEET | 0.8997 | 0.8360 | 195 | 1.000 |
| BUY_ACTIVE_RATE | 0.9978 | 0.9963 | 195 | 1.000 |
| BUY_CONCENTRATE | 0.9683 | 0.8880 | 195 | 1.000 |
| BUY_NUMBER | 0.9999 | 0.9999 | 195 | 1.000 |
| BUY_RATIO_L | 0.8641 | 0.6369 | 195 | 1.000 |
| BUY_RATIO_L_TRANS_O | 0.9857 | 0.7786 | 195 | 1.000 |
| BUY_T_OR_CP | 1.0000 | 0.9999 | 195 | 0.886 |
| BUY_T_OR_OP1 | 1.0000 | 0.9990 | 195 | 0.883 |
| BUY_T_OR_OP2 | 1.0000 | 0.9994 | 195 | 0.883 |
| BUY_W_OR_OP1 | 1.0000 | 0.9994 | 195 | 0.883 |
| CPQSI | 0.9445 | 0.9120 | 195 | 1.000 |
| DEAL_AMOUNT_VOL | 0.8626 | 0.7904 | 195 | 1.000 |
| DOWN_LIMIT | 1.0000 | 0.9995 | 195 | 0.950 |
| EARLY_BUY_SELL_RATIO | 1.0000 | 0.9986 | 195 | 1.000 |
| ESI | 0.7971 | 0.6207 | 195 | 0.997 |
| INTENT_INT_OPEN | 0.9016 | 0.6496 | 195 | 1.000 |
| INTENT_RATIO_OPEN | 0.9636 | 0.9207 | 195 | 1.000 |
| JUMP_RET | 0.8026 | 0.7474 | 195 | 0.971 |
| LAST_HALF_MINUTE_RET | 0.8885 | 0.8333 | 195 | 0.967 |
| LAST_MINUTE_RET | 0.9107 | 0.8667 | 195 | 0.964 |
| LAST_QUARTER_MINUTE_RET | 0.8759 | 0.8172 | 195 | 0.971 |
| LIMIT_BUY_LIMIT_OR | 1.0000 | 0.9984 | 195 | 1.000 |
| LMS | 0.9831 | 0.9622 | 195 | 0.886 |
| L_ACT | 0.9741 | 0.9437 | 195 | 0.974 |
| L_ORDER_RATIO | 0.9907 | 0.9137 | 195 | 0.886 |
| MARKET_BUY_MARKET_OR | 0.9697 | 0.8912 | 195 | 0.904 |
| MARKET_B_LIMIT_B_OR | 0.9768 | 0.9211 | 195 | 0.869 |
| MARKET_B_LIMIT_S_OR | 0.9785 | 0.9257 | 195 | 0.869 |
| MARKET_LIMIT_OR | 0.9852 | 0.9177 | 195 | 1.000 |
| MARKET_OR | 0.9851 | 0.9168 | 195 | 1.000 |
| MARKET_S_LIMIT_B_OR | 0.9863 | 0.8842 | 195 | 0.914 |
| MARKET_S_LIMIT_S_OR | 0.9857 | 0.8836 | 195 | 0.914 |
| MCI_IMB | 0.9544 | 0.8152 | 195 | 1.000 |
| M_ACT | 0.9899 | 0.9805 | 195 | 0.998 |
| M_ORDER_RATIO | 0.9899 | 0.9430 | 195 | 0.886 |
| NET_ACTIVE_INT_OPEN | 0.9549 | 0.8359 | 195 | 1.000 |
| NET_BUY_RATIO_L | 0.8640 | 0.8044 | 195 | 1.000 |
| NET_INFLOW_L_RATIO_L | 0.8511 | 0.7501 | 195 | 1.000 |
| OIR | 0.9778 | 0.8674 | 195 | 1.000 |
| ORDER_CONCENTRATE | 0.9725 | 0.9093 | 195 | 1.000 |
| ORDER_ISLAND_BUY_MU | 1.0000 | 0.9985 | 195 | 0.886 |
| ORDER_ISLAND_BUY_SD | 0.9998 | 0.9967 | 195 | 0.886 |
| ORDER_ISLAND_SELL_MU | 0.9999 | 0.9985 | 195 | 0.886 |
| ORDER_ISLAND_SELL_SD | 0.9999 | 0.9972 | 195 | 0.886 |
| ORDER_RATIO_L | 0.8410 | 0.6122 | 195 | 1.000 |
| OVERNIGHT_RET | 0.9731 | 0.9357 | 195 | 0.973 |
| PRESSURE | 0.9609 | 0.7440 | 195 | 0.998 |
| PRSI | 0.9971 | 0.9804 | 195 | 1.000 |
| RL_OBC_ORDER_RATIO | 0.9528 | 0.8841 | 195 | 1.000 |
| SB_SB_BS_LS_BFC | 0.9887 | 0.9595 | 195 | 1.000 |
| SB_SB_SS_LS | 0.9860 | 0.9499 | 195 | 1.000 |
| SELL_ACTIVE_RATE | 0.9978 | 0.9963 | 195 | 1.000 |
| SELL_CONCENTRATE | 0.9671 | 0.9465 | 195 | 1.000 |
| SELL_NUMBER | 0.9999 | 0.9998 | 195 | 1.000 |
| SELL_PLUS_BUY | 1.0000 | 0.9999 | 195 | 1.000 |
| SELL_RATIO_L | 0.8644 | 0.5949 | 195 | 1.000 |
| SELL_SUB_BUY | 0.9996 | 0.9991 | 195 | 1.000 |
| SELL_T_OR_CP | 1.0000 | 0.9998 | 195 | 0.886 |
| SELL_T_OR_OP1 | 1.0000 | 0.9994 | 195 | 0.883 |
| SELL_T_OR_OP2 | 1.0000 | 0.9996 | 195 | 0.883 |
| SELL_W_OR_OP1 | 1.0000 | 0.9995 | 195 | 0.883 |
| SHORT_B_LONG_S_1P0 | 0.9861 | 0.9195 | 195 | 1.000 |
| SPREAD_DATE | 0.9743 | 0.8633 | 195 | 1.000 |
| STAGE_ONE_COMMISSION | 0.8339 | 0.8069 | 195 | 0.936 |
| STAGE_ONE_DOWN_LIMIT | 0.9994 | 0.9979 | 195 | 0.936 |
| STAGE_ONE_RET | 0.9934 | 0.9815 | 195 | 0.936 |
| STAGE_ONE_UP_LIMIT | 0.9987 | 0.9959 | 195 | 0.936 |
| STAGE_TWO_CLOSE | 1.0000 | 1.0000 | 195 | 1.000 |
| STAGE_TWO_COMMISSION | 0.8130 | 0.7663 | 195 | 0.936 |
| STAGE_TWO_LAST_UP | 0.8339 | 0.6527 | 195 | 0.952 |
| STAGE_TWO_LEAVE_RATIO | 0.9855 | 0.9686 | 195 | 0.973 |
| STAGE_TWO_RET | 0.9156 | 0.8594 | 195 | 0.942 |
| S_ACT | 0.9973 | 0.9948 | 195 | 0.998 |
| S_ORDER_RATIO | 0.9949 | 0.9123 | 195 | 0.886 |
| TOX | 0.9277 | 0.8746 | 195 | 0.886 |
| TRADE_CBUY_RATIO | 1.0000 | 0.9990 | 195 | 0.886 |
| TRADE_CRATIO | 1.0000 | 0.9993 | 195 | 0.886 |
| TRADE_CSELL_RATIO | 1.0000 | 0.9993 | 195 | 0.886 |
| TRADE_IMB_FOLLOW | 0.9570 | 0.8087 | 195 | 1.000 |
| TRADE_IMB_ISOLATE | 0.9815 | 0.9714 | 195 | 1.000 |
| T_OR_CP | 1.0000 | 0.9999 | 195 | 0.886 |
| T_OR_OP1 | 1.0000 | 0.9995 | 195 | 0.883 |
| T_OR_OP2 | 1.0000 | 0.9995 | 195 | 0.883 |
| UP_LIMIT | 0.9992 | 0.9969 | 195 | 0.950 |
| VOI | 0.8947 | 0.7437 | 195 | 1.000 |
| VOLUME_RATIO_AUCTION | 0.9508 | 0.8596 | 195 | 0.973 |
| WEIGHTED_PRICE | 1.0000 | 1.0000 | 195 | 1.000 |
| W_OR_OP1 | 1.0000 | 0.9997 | 195 | 0.883 |
| XLS_ORDER_RATIO | 0.9931 | 0.9821 | 195 | 0.886 |
| X_ACT | 0.9357 | 0.8644 | 195 | 0.707 |
