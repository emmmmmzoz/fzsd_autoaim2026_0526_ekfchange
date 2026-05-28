#!/usr/bin/env python3
"""Generate the EKF Tracker Debugging Manual (Word document)."""
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
import datetime

doc = Document()

# ── Style setup ──────────────────────────────────────────────
style = doc.styles['Normal']
style.font.name = '等线'
style.font.size = Pt(11)
style.paragraph_format.space_after = Pt(6)
style.paragraph_format.line_spacing = 1.25

for level in range(1, 4):
    heading_style = doc.styles[f'Heading {level}']
    heading_style.font.name = '微软雅黑'
    heading_style.font.color.rgb = RGBColor(0x1A, 0x56, 0xDB)

# Helper: add a code block
def add_code(doc, text, language=""):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.left_indent = Cm(1)
    run = p.add_run(text)
    run.font.name = 'Consolas'
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
    return p

def add_note(doc, text):
    p = doc.add_paragraph()
    run = p.add_run("⚠ " + text)
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0xCC, 0x66, 0x00)
    return p

def add_tip(doc, text):
    p = doc.add_paragraph()
    run = p.add_run("💡 " + text)
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x00, 0x80, 0x00)
    return p

# ── Cover / Title ────────────────────────────────────────────
title = doc.add_heading('自瞄EKF跟踪器调试手册', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

meta = doc.add_paragraph()
meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
meta.add_run(f'版本 1.0  |  生成日期: {datetime.date.today().isoformat()}').font.size = Pt(10)

doc.add_paragraph()  # spacer

# ── 1. Overview ──────────────────────────────────────────────
doc.add_heading('一、项目背景与问题诊断', level=1)

doc.add_paragraph(
    '本手册记录了对 armor_tracker EKF 跟踪器的系统性调试过程。原始代码存在以下核心问题：'
    '当目标同时进行平移运动和装甲板旋转时，系统无法维持稳定跟踪，表现为频繁丢失目标、'
    '半径估计塌缩、yaw预测严重滞后。'
)

doc.add_heading('根本原因', level=2)
doc.add_paragraph(
    '经过分析，根本原因是两个相互关联的Bug形成了恶性循环：'
)

doc.add_paragraph(
    'Bug 1 - Q矩阵自适应逻辑颠倒：原始代码使用 exp(-dy) 调整过程噪声。'
    '当 yaw 差异（dy）很大时，exp(-dy) 趋近于0，导致过程噪声取最小值——'
    '这意味着在跟踪最不准确的时候，EKF反而最信任有缺陷的CV模型。'
    '恰好在旋转目标上，yaw差异持续很大，EKF陷入"过度自信"状态。', style='List Bullet'
)

doc.add_paragraph(
    'Bug 2 - 装甲板跳变导致状态机回退：旋转目标会频繁触发装甲板跳变，'
    '每次跳变在 DETECTING 状态时直接导致 LOST（丢失），跟踪器永远无法进入 TRACKING 状态；'
    '同时跳变后的状态重置将速度估计清零，破坏了所有运动模型的先验知识。', style='List Bullet'
)

doc.add_paragraph()

# ── 2. Code Changes ──────────────────────────────────────────
doc.add_heading('二、代码改动清单', level=1)

doc.add_paragraph(
    '以下所有改动集中在两个文件中：armor_tracker/tracker_node.cpp（EKF模型定义）'
    '和 armor_tracker/tracker.cpp（状态机与跳变处理）。'
)

# 2.1 tracker_node.cpp
doc.add_heading('2.1  tracker_node.cpp — EKF模型修正', level=2)

doc.add_heading('改动1：Q矩阵 q_y_vy 复制粘贴错误', level=3)
doc.add_paragraph('位置：u_q lambda 函数，原第101行')
doc.add_paragraph('原代码将 yaw 位置-速度的交叉项错误地使用了 xyz 的噪声系数，导致 yaw 维度的过程噪声与实际物理模型不匹配。')
add_code(doc,
    '// 修改前：\n'
    'double q_y_y = pow(t,4)/4 * s2q_yaw, q_y_vy = pow(t,3)/2 * s2q_yaw;\n'
    '// 第二项原来错误地使用了 s2q_xyz 变量（代码中的 x），\n'
    '// 导致 yaw 维度的位置-速度交叉噪声使用了错误系数。'
)

doc.add_heading('改动2：移除有Bug的自适应Q，改用常值过程噪声', level=3)
doc.add_paragraph('位置：u_q lambda 函数体')
doc.add_paragraph(
    '原始自适应逻辑 s2q = s2q_max * exp(-dy) + s2q_min * (1-exp(-dy)) 的 exp 方向颠倒了：'
    'dy 大（匹配差）时 → exp(-dy)≈0 → s2q取最小值（应该取最大值）；'
    'dy 小（匹配好）时 → exp(-dy)≈1 → s2q取最大值（应该取最小值）。'
    '修复方案：直接使用恒定的 s2q_max 值，避免错误的数学耦合。'
)
add_code(doc,
    '// 修改后：\n'
    'double s2q_xyz = s2qxyz_max_;   // 常量，不再自适应\n'
    'double s2q_yaw = s2qyaw_max_;\n'
    'double s2q_r   = 1e-6;         // r 是固定几何参数，噪声极小'
)

doc.add_heading('改动3：初始协方差 P0 中 r 状态', level=3)
doc.add_paragraph('位置：p0.diagonal() 初始化')
doc.add_paragraph(
    'r（装甲板半径）是固定物理参数，初始不确定性应从 1.0 降至极小值，'
    '防止 EKF 在收敛初期将 r 拉偏到错误方向。'
)
add_code(doc,
    '// 修改后：\n'
    'Eigen::DiagonalMatrix<double, 9> p0;\n'
    'p0.setIdentity();\n'
    'p0.diagonal()(8) = 1e-4;  // r 的初始不确定性极低'
)

# 2.2 tracker.cpp
doc.add_heading('2.2  tracker.cpp — 状态机与跳变处理', level=2)

doc.add_heading('改动4：EKF 初始化时根据装甲板类型选择半径', level=3)
doc.add_paragraph('位置：initEKF() 函数')
add_code(doc,
    '// 修改前：\n'
    'double r = 0.2;  // 硬编码\n\n'
    '// 修改后：\n'
    'double r = (a.type == "large") ? 0.30 : 0.20;'
)

doc.add_heading('改动5：r 过程噪声', level=3)
doc.add_paragraph('位置：u_q lambda（见改动2）')
doc.add_paragraph('r 的 σ²_q 从 80.0（配置文件值）降至代码中硬编码的 1e-6。r 是固定几何参数，不需要过程噪声。')

doc.add_heading('改动6：r 钳位范围调整', level=3)
doc.add_paragraph('位置：Tracker::update() 函数，target_state(8) 钳位处')
add_code(doc,
    '// 修改前：下限 0.12，上限 0.40\n'
    '// 修改后：下限 0.08，上限 0.50\n'
    'if (target_state(8) < 0.08) target_state(8) = 0.08;\n'
    'else if (target_state(8) > 0.50) target_state(8) = 0.50;'
)
doc.add_paragraph('理由：实际装甲板最小半径约 0.08m（哨兵顶部），最大约 0.42m（大型装甲板）。之前的 0.12 下限过于激进。')

doc.add_heading('改动7：装甲板跳变条件修复', level=3)
doc.add_paragraph('位置：Tracker::update()，装甲板跳变条件（约第143行）')
doc.add_paragraph(
    '原代码的跳变条件只检查了 same_id_armors_count==1 和 yaw_diff > max_match_yaw_diff_，'
    '但遗漏了位置距离检查。即使目标跳到很远的位置，只要yaw差异大就会触发跳变。'
)
add_code(doc,
    '// 修改前：\n'
    'else if (same_id_armors_count == 1 &&\n'
    '         yaw_diff > max_match_yaw_diff_) {\n\n'
    '// 修改后：增加位置距离条件\n'
    'else if (same_id_armors_count == 1 &&\n'
    '         yaw_diff > max_match_yaw_diff_ &&\n'
    '         min_position_diff < max_match_distance_) {'
)

doc.add_heading('改动8：跳变时保留速度估计', level=3)
doc.add_paragraph('位置：handleArmorJump() 函数中的状态重置部分')
doc.add_paragraph(
    '原代码在跳变后重置状态时，将所有速度分量（vxc, vyc, vza, vyaw）清零。'
    '但装甲板跳变只是装甲板面的切换，不改变机器人的物理运动——速度应该保留。'
)
add_code(doc,
    '// 修改前：target_state 全部重新初始化（速度归零）\n\n'
    '// 修改后：只重算位置，保留速度\n'
    'target_state(0) = p.x + r * cos(yaw);  // 只更新 xc\n'
    'target_state(2) = p.y + r * sin(yaw);  // 只更新 yc\n'
    'target_state(4) = p.z;                 // 只更新 za\n'
    '// v_xc, v_yc, v_za, v_yaw 全部保留'
)

doc.add_heading('改动9：跳变在状态机中视为有效匹配', level=3)
doc.add_paragraph('位置：Tracker::update() 状态机部分（DETECTING/TRACKING/TEMP_LOST）')
doc.add_paragraph(
    '引入 bool armor_jumped 标志。当装甲板发生跳变时：'
)
doc.add_paragraph('DETECTING 状态：matched || armor_jumped → 计数递增，能正常进入 TRACKING', style='List Bullet')
doc.add_paragraph('TRACKING 状态：!matched && !armor_jumped → 不因跳变回退到 TEMP_LOST', style='List Bullet')
doc.add_paragraph('TEMP_LOST 状态：armor_jumped 可将状态恢复到 TRACKING', style='List Bullet')

doc.add_heading('改动10：配置文件参数调整', level=3)
doc.add_paragraph('位置：node_params.yaml，armor_tracker 节点参数')
doc.add_paragraph(
    '这是最关键的性能调优改动。原始 Q 参数（s2q_xyz = 5e-3, s2q_yaw = 8e-3）'
    '导致过程噪声在数值上几乎为零（q_vel ≈ 1e-5），EKF 的速度分量需要上千帧才能收敛。'
)
add_code(doc,
    '# 修改后的配置\n'
    'ekf:\n'
    '  sigma2_q_xyz_max: 1.0     # 修改前: 5e-3  (200x)\n'
    '  sigma2_q_xyz_min: 0.5     # 修改前: 1e-3\n'
    '  sigma2_q_yaw_max: 50.0    # 修改前: 8e-3  (6250x)\n'
    '  sigma2_q_yaw_min: 25.0    # 修改前: 4e-3\n'
    'tracker:\n'
    '  lead_time: 0.03           # 修改前: 0.01'
)

doc.add_paragraph()

# ── 3. Launch & Visualization ────────────────────────────────
doc.add_heading('三、系统启动与可视化', level=1)

doc.add_heading('3.1 前置条件', level=2)
doc.add_paragraph('以下操作均在 Ubuntu 22.04 + ROS 2 Humble 环境下进行。')
doc.add_paragraph('确保已完成 colcon build 并 source 了工作空间：')
add_code(doc,
    'cd ~/ws_autoaim\n'
    'colcon build --symlink-install\n'
    'source install/setup.sh'
)

doc.add_heading('3.2 清理残留进程', level=2)
doc.add_paragraph(
    '每次测试前务必清理之前残留的 ROS 进程，否则会导致 DDS 共享内存冲突。'
)
add_code(doc,
    '# 一键清理所有相关进程\n'
    'ps aux | grep -E "(ros2 launch|video_to_ros|armor_detector|armor_tracker|'
    'vision_attacker|static_transform|robot_state)" | grep -v grep | '
    'awk \'{print $2}\' | xargs -r kill -9'
)
add_note(doc, '多次启动后可能残留多个 static_transform_publisher 和 robot_state_publisher 实例，务必全部清理。')

doc.add_heading('3.3 使用测试视频启动（离线调试）', level=2)
doc.add_paragraph('测试启动文件：video_test.launch.py')
doc.add_paragraph('该文件启动以下节点：')
doc.add_paragraph('video_to_ros — 将 MP4 视频文件发布为 /image_raw 话题', style='List Bullet')
doc.add_paragraph('static_transform_publisher — 发布 aim_odom → aim_gimbal_link 静态变换', style='List Bullet')
doc.add_paragraph('robot_state_publisher — 发布 URDF 定义的 TF 树', style='List Bullet')
doc.add_paragraph('armor_detector_node — YOLO+OpenVINO 装甲板检测', style='List Bullet')
doc.add_paragraph('armor_tracker_node — EKF 跟踪器（延迟 2 秒启动，等待检测器就绪）', style='List Bullet')
doc.add_paragraph('vision_attacker_node — 轨迹预测与火控解算', style='List Bullet')

add_code(doc,
    '# 启动测试流水线（使用 test2.mp4 作为输入）\n'
    'ros2 launch rm_vision_bringup video_test.launch.py \\\n'
    '    video_path:=/home/dw/Downloads/test2.mp4\n\n'
    '# 或使用其他视频文件\n'
    'ros2 launch rm_vision_bringup video_test.launch.py \\\n'
    '    video_path:=/path/to/your/video.mp4 \\\n'
    '    scale:=0.5'
)

add_tip(doc, 'scale 参数控制视频缩放比例（默认 0.5）。视频原分辨率 3840x2160 → 缩放后 720x540，与相机标定参数匹配。')

doc.add_heading('3.4 使用真实相机启动（在线调试）', level=2)
add_code(doc,
    '# 启动完整系统（包括相机驱动、串口通信）\n'
    'ros2 launch rm_vision_bringup vision_bringup.launch.py\n\n'
    '# 仅启动视觉流水线（无硬件依赖）\n'
    'ros2 launch rm_vision_bringup no_hardware.launch.py'
)

doc.add_heading('3.5 可视化界面 — RViz2', level=2)
doc.add_paragraph('使用 RViz2 实时查看跟踪状态和装甲板位置：')

add_code(doc,
    '# 在另一个终端中启动 RViz2\n'
    'rviz2'
)

doc.add_paragraph('RViz2 配置步骤：', style='List Number')
doc.add_paragraph('设置 Fixed Frame 为 aim_odom', style='List Number')
doc.add_paragraph('添加 TF 显示：Add → By display type → TF → OK', style='List Number')
doc.add_paragraph('添加 Marker 显示：Add → By topic → /tracker/marker → MarkerArray → OK', style='List Number')
doc.add_paragraph('添加图像显示：Add → By topic → /image_raw → Image → OK（查看检测器输出的原始画面）', style='List Number')

doc.add_paragraph()
doc.add_paragraph('Marker 含义说明：')
doc.add_paragraph('绿色球体 — 估计的机器人中心位置（xc, yc, za+dz/2）', style='List Bullet')
doc.add_paragraph('红/绿色箭头（linear_v）— 估计的线速度方向与大小', style='List Bullet')
doc.add_paragraph('蓝/绿色箭头（angular_v）— 估计的角速度', style='List Bullet')
doc.add_paragraph('多个小方块（armors）— 各装甲板面板的推算位置', style='List Bullet')

doc.add_heading('3.6 命令行终端监控', level=2)
doc.add_paragraph('无需 RViz2 也可通过命令行实时查看关键数据：')

add_code(doc,
    '# 监控跟踪状态（最重要）\n'
    'ros2 topic echo /tracker/target --field tracking\n\n'
    '# 监控完整目标状态\n'
    'ros2 topic echo /tracker/target\n\n'
    '# 监控关键参数\n'
    'ros2 topic echo /tracker/target --field radius_1\n'
    'ros2 topic echo /tracker/target --field radius_2\n'
    'ros2 topic echo /tracker/target --field v_yaw\n'
    'ros2 topic echo /tracker/target --field dz\n\n'
    '# 监控跟踪器匹配信息\n'
    'ros2 topic echo /tracker/info\n\n'
    '# 查看检测器输出（原始装甲板检测）\n'
    'ros2 topic echo /detector/armors\n\n'
    '# 查看日志中的警告信息\n'
    'ros2 topic echo /rosout | grep -E "(Armor jump|No matched|Reset)"\n\n'
    '# 检查 TF 变换树\n'
    'ros2 run tf2_tools view_frames && evince frames.pdf'
)

doc.add_paragraph()

# ── 4. Key Parameters ────────────────────────────────────────
doc.add_heading('四、重点调试参数', level=1)

doc.add_paragraph(
    '所有可调参数位于 node_params.yaml 的 /armor_tracker 命名空间下。'
    '以下按重要性排序。'
)

doc.add_heading('4.1 过程噪声 —— 最关键的参数组', level=2)
doc.add_paragraph(
    '过程噪声 Q 决定了 EKF 对CV（常速度）模型的信任程度。'
    '值越大，EKF 越信任测量值，速度适应越快；值越小，EKF 越平滑但响应越慢。'
)

# Parameter table
table = doc.add_table(rows=5, cols=5, style='Light Shading Accent 1')
hdr = table.rows[0].cells
hdr[0].text = '参数名'
hdr[1].text = '当前值'
hdr[2].text = '旧值'
hdr[3].text = '作用'
hdr[4].text = '调试建议'

data = [
    ['sigma2_q_yaw_max', '50.0', '8e-3',
     'yaw 角速度的最大假设方差（σ²）。决定了 EKF 多快能学会目标的旋转速率。',
     '如果 "Armor jump!" 警告频繁，增大此值（每次 2-5x）。\n'
     '如果 yaw 估计抖动严重，减小此值。\n典型范围：10 ~ 200'],
    ['sigma2_q_yaw_min', '25.0', '4e-3',
     'yaw 角速度的最小假设方差（当前使用常量Q，此值暂未激活）。',
     '如需恢复自适应Q，此值为良好匹配时的噪声。'],
    ['sigma2_q_xyz_max', '1.0', '5e-3',
     '位置（x/y/z）加速度的最大假设方差。决定了 EKF 多快能适应目标的平移加速度变化。',
     '如果目标速度估计滞后明显，增大此值。\n'
     '如果位置估计噪声太大，减小此值。\n典型范围：0.1 ~ 10'],
    ['sigma2_q_xyz_min', '0.5', '1e-3',
     '位置加速度的最小假设方差（当前使用常量Q，此值暂未激活）。',
     '如需恢复自适应Q，此值为良好匹配时的噪声。'],
]

for i, row_data in enumerate(data):
    row = table.rows[i + 1].cells
    for j, val in enumerate(row_data):
        row[j].text = val

doc.add_paragraph()

doc.add_heading('4.2 测量噪声', level=2)

table2 = doc.add_table(rows=4, cols=4, style='Light Shading Accent 1')
hdr2 = table2.rows[0].cells
hdr2[0].text = '参数名'
hdr2[1].text = '当前值'
hdr2[2].text = '作用'
hdr2[3].text = '调试建议'

data2 = [
    ['r_yaw', '0.3', 'yaw 测量的噪声方差。值越大，EKF 越不信任测量 yaw，越依赖模型预测。',
     '如果 yaw 测量噪声大（PnP 解算不稳），可增大到 0.5~1.0。\n'
     '如果 yaw 测量准确但跟踪滞后，可减小到 0.1~0.2。\n典型范围：0.1 ~ 1.0'],
    ['r_xyz_factor', '4e-3', '位置测量噪声的缩放因子。实际 R = r_xyz_factor × |z_measured|。\n'
     '值越大，越信任模型预测而非测量。',
     '如果检测器输出抖动，可增大（如 0.01）。\n'
     '如果检测器输出稳定但跟踪滞后，可减小。\n典型范围：0.001 ~ 0.02'],
    ['sigma2_q_r', '80.0（代码中已覆盖为 1e-6）',
     'r（半径）的过程噪声。当前代码中已硬编码 1e-6，此配置值不再生效。',
     '如需恢复 r 的自适应学习，修改 tracker_node.cpp 中 u_q 的 s2q_r 值。'],
]

for i, row_data in enumerate(data2):
    row = table2.rows[i + 1].cells
    for j, val in enumerate(row_data):
        row[j].text = val

doc.add_paragraph()

doc.add_heading('4.3 匹配与状态机参数', level=2)

table3 = doc.add_table(rows=5, cols=4, style='Light Shading Accent 1')
hdr3 = table3.rows[0].cells
hdr3[0].text = '参数名'
hdr3[1].text = '当前值'
hdr3[2].text = '作用'
hdr3[3].text = '调试建议'

data3 = [
    ['max_match_distance', '0.5',
     '测量装甲板位置与EKF预测位置的最大允许距离（米）。超过此距离认为不匹配。',
     '快速目标可能需要增大（1.0~2.0）。\n'
     '近距离目标可收紧（0.3）。\n注意：此值同时影响装甲板跳变检测。'],
    ['max_match_yaw_diff', '1.0',
     '测量 yaw 与 EKF 预测 yaw 的最大允许差异（弧度）。超过此值触发 yaw 不匹配检查。',
     '旋转极快的目标（>5 rad/s）可增大到 1.5~2.0。\n'
     '如果误触发过多跳变，可适当增大。\n典型范围：0.5 ~ 2.0'],
    ['tracking_thres', '5',
     'DETECTING → TRACKING 转换所需的连续匹配帧数。',
     '如果进入 TRACKING 太慢，减小此值（3~4）。\n'
     '如果误进入 TRACKING 太快，增大此值（8~10）。'],
    ['lost_time_thres', '0.2',
     'TEMP_LOST → LOST 转换的时间阈值（秒）。在此期间内如果恢复匹配，回到 TRACKING。',
     '对于间歇性遮挡场景，可增大（0.3~0.5）。\n'
     '对于需要快速切换目标的场景，可减小（0.1）。\n典型范围：0.1 ~ 0.5'],
]

for i, row_data in enumerate(data3):
    row = table3.rows[i + 1].cells
    for j, val in enumerate(row_data):
        row[j].text = val

doc.add_paragraph()

doc.add_heading('4.4 时间与延迟参数', level=2)

table4 = doc.add_table(rows=3, cols=4, style='Light Shading Accent 1')
hdr4 = table4.rows[0].cells
hdr4[0].text = '参数名'
hdr4[1].text = '当前值'
hdr4[2].text = '作用'
hdr4[3].text = '调试建议'

data4 = [
    ['lead_time', '0.03',
     'EKF 预测的提前量（秒）。predict_dt = dt + lead_time，用于补偿从检测到执行的流水线延迟。',
     '如果跟踪滞后于实际目标，增大此值。\n'
     '如果预测过度超前导致振荡，减小此值。\n典型范围：0.01 ~ 0.10'],
    ['max_armor_distance', '10.0',
     '装甲板在 XOY 平面内的最大允许距离（米）。超过此距离的检测被过滤。',
     '远距离场景可能需要增大（15~20）。\n'
     '减少误检可降低（5~8）。'],
]

for i, row_data in enumerate(data4):
    row = table4.rows[i + 1].cells
    for j, val in enumerate(row_data):
        row[j].text = val

doc.add_paragraph()

# ── 5. Debugging Workflow ────────────────────────────────────
doc.add_heading('五、典型调试流程', level=1)

doc.add_heading('5.1 场景A：目标纯平移但跟踪滞后', level=2)
doc.add_paragraph('症状：target_state 的 position 与真实目标位置有明显延迟，velocity 估计偏低。')
doc.add_paragraph('排查步骤：')
doc.add_paragraph('增大 sigma2_q_xyz_max（当前 1.0，尝试 2.0 → 5.0 → 10.0）', style='List Number')
doc.add_paragraph('增大 lead_time（当前 0.03，尝试 0.05 → 0.08）', style='List Number')
doc.add_paragraph('检查 /tracker/info 的 position_diff 是否持续偏大', style='List Number')

doc.add_heading('5.2 场景B：目标旋转时频繁 "Armor jump!"', level=2)
doc.add_paragraph('症状：日志中每秒出现 3 次以上 "Armor jump!" 警告，aimYaw 跳变剧烈。')
doc.add_paragraph('排查步骤：')
doc.add_paragraph('增大 sigma2_q_yaw_max（当前 50.0，尝试 100 → 200）', style='List Number')
doc.add_paragraph('增大 max_match_yaw_diff（当前 1.0，尝试 1.5 → 2.0）', style='List Number')
doc.add_paragraph('检查检测器是否持续输出相同 ID 的装甲板', style='List Number')

doc.add_heading('5.3 场景C：radius_1 持续塌缩到 0.08（下限）', level=2)
doc.add_paragraph('症状：radius_1 无法收敛到正确的装甲板半径（small: 0.20, large: 0.30）')
doc.add_paragraph('排查步骤：')
doc.add_paragraph('检查检测器输出的 armor.type 是否正确', style='List Number')
doc.add_paragraph('确认 s2q_r 在 tracker_node.cpp 中为 1e-6（不应被配置覆盖）', style='List Number')
doc.add_paragraph('如果 radius 在两个值之间振荡，说明跳变检测正常；如果持续单边漂移，检查 dz 和 another_r 逻辑', style='List Number')

doc.add_heading('5.4 场景D：跟踪频繁丢失（tracking 在 true/false 间振荡）', level=2)
doc.add_paragraph('排查步骤：')
doc.add_paragraph('增大 lost_time_thres（当前 0.2，尝试 0.4 → 0.6）', style='List Number')
doc.add_paragraph('增大 tracking_thres（当前 5，尝试 8 → 10，使进入 TRACKING 更严格）', style='List Number')
doc.add_paragraph('检查检测器是否间歇性漏检（/detector/armors 是否时常为空）', style='List Number')

doc.add_heading('5.5 通用健康检查清单', level=2)
doc.add_paragraph('每次调参后，按以下清单验证：')
doc.add_paragraph('tracking 字段持续为 True（超过 10 秒不间断）', style='List Bullet')
doc.add_paragraph('radius_1 在合理范围内收敛（small: 0.17~0.23, large: 0.26~0.34）', style='List Bullet')
doc.add_paragraph('v_yaw 不为零（旋转目标应有显著的角速度估计）', style='List Bullet')
doc.add_paragraph('"Armor jump!" 警告频率低于 1 次/秒', style='List Bullet')
doc.add_paragraph('"No matched armor found!" 不应连续出现超过 3 次', style='List Bullet')
doc.add_paragraph('aimYaw 变化平滑，无 ±30° 以上的跳变（除非目标真实急转弯）', style='List Bullet')

doc.add_paragraph()

# ── 6. Diagnostic Commands ───────────────────────────────────
doc.add_heading('六、常用诊断命令速查', level=1)

add_code(doc,
    '# ===== 跟踪状态 =====\n'
    'ros2 topic echo /tracker/target --once           # 快照查看\n'
    'ros2 topic hz /tracker/target                     # 发布频率\n\n'
    '# ===== 检测器状态 =====\n'
    'ros2 topic echo /detector/armors --once           # 快照查看\n'
    'ros2 topic hz /detector/armors                    # 检测频率\n\n'
    '# ===== TF 变换树 =====\n'
    'ros2 run tf2_tools view_frames                    # 生成 PDF 帧图\n'
    'ros2 run tf2_ros tf2_echo aim_odom aim_camera_optical_frame  # 查特定变换\n\n'
    '# ===== 日志过滤 =====\n'
    'ros2 topic echo /rosout | grep -E "\\[armor_tracker\\]"  # 只看跟踪器日志\n\n'
    '# ===== 话题列表 =====\n'
    'ros2 topic list                                    # 列出所有话题\n'
    'ros2 node list                                     # 列出所有节点\n\n'
    '# ===== 重设跟踪器 =====\n'
    'ros2 service call /tracker/reset std_srvs/srv/Trigger  # 强制重设\n'
    'ros2 service call /tracker/change std_srvs/srv/Trigger # 强制切换目标'
)

doc.add_paragraph()

# ── 7. Appendix ──────────────────────────────────────────────
doc.add_heading('附录：关键文件索引', level=1)

file_table = doc.add_table(rows=9, cols=3, style='Light Shading Accent 1')
fhdr = file_table.rows[0].cells
fhdr[0].text = '文件'
fhdr[1].text = '路径'
fhdr[2].text = '说明'

files = [
    ['tracker_node.cpp', 'armor_tracker/src/tracker_node.cpp',
     'EKF 模型定义（f, h, J_f, J_h, Q, R, P0）和 ROS 回调'],
    ['tracker.cpp', 'armor_tracker/src/tracker.cpp',
     '跟踪器状态机、初始化、装甲板跳变处理'],
    ['tracker.hpp', 'armor_tracker/include/armor_tracker/tracker.hpp',
     'Tracker 类声明和数据结构'],
    ['extended_kalman_filter.cpp', 'armor_tracker/src/extended_kalman_filter.cpp',
     '通用 EKF 实现（predict/update）'],
    ['node_params.yaml', 'rm_vision_bringup/config/node_params.yaml',
     '所有可调参数的配置文件'],
    ['launch_params.yaml', 'rm_vision_bringup/config/launch_params.yaml',
     '启动参数（坐标系偏移、日志级别）'],
    ['video_test.launch.py', 'rm_vision_bringup/launch/video_test.launch.py',
     '离线视频测试启动文件'],
    ['video_to_ros.py', 'tools/video_to_ros.py',
     '视频转 ROS 话题工具（支持缩放、循环播放）'],
]

for i, row_data in enumerate(files):
    row = file_table.rows[i + 1].cells
    for j, val in enumerate(row_data):
        row[j].text = val

doc.add_paragraph()

# ── Footer ───────────────────────────────────────────────────
doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run('— 文档结束 —').font.size = Pt(9)

# Save
output_path = '/home/dw/ws_autoaim/tools/EKF调试手册.docx'
doc.save(output_path)
print(f'Manual saved to: {output_path}')
