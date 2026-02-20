import os
import hashlib
import shutil
import time
import tkinter as tk
from tkinter import filedialog
import streamlit as st
from collections import defaultdict

# --- 核心机制：唤起系统原生文件夹选择器 ---
def select_folder():
    """使用 tkinter 唤起系统文件夹选择弹窗，并置顶显示"""
    root = tk.Tk()
    root.withdraw() # 隐藏主窗口
    root.wm_attributes('-topmost', 1) # 强制弹窗置顶，避免被浏览器遮挡
    folder_path = filedialog.askdirectory(master=root, title="请选择要扫描或存放的文件夹")
    root.destroy()
    return folder_path

# --- 核心函数：支持长路径与采样指纹 ---
def get_file_hash(filepath):
    """计算文件指纹，大文件采用头中尾采样提升速度"""
    try:
        if os.name == 'nt' and not filepath.startswith('\\\\?\\'):
            full_path = '\\\\?\\' + os.path.abspath(filepath)
        else:
            full_path = filepath

        if not os.path.exists(full_path) or os.path.isdir(full_path):
            return None

        filesize = os.path.getsize(full_path)
        if filesize == 0: return None

        sha256 = hashlib.sha256()
        with open(full_path, 'rb') as f:
            if filesize < 1024 * 1024 * 10: 
                sha256.update(f.read())
            else: 
                sha256.update(f.read(1024 * 1024))
                f.seek(filesize // 2)
                sha256.update(f.read(1024 * 1024))
                f.seek(-1024 * 1024, 2)
                sha256.update(f.read(1024 * 1024))
        return sha256.hexdigest()
    except:
        return None

# --- UI 配置与页面状态初始化 ---
st.set_page_config(page_title="芯无旁骛·多源智能去重", page_icon="💡", layout="wide")

# 初始化 session_state 以保存用户交互状态
if 'input_paths' not in st.session_state:
    st.session_state.input_paths = []
if 'trash_path' not in st.session_state:
    st.session_state.trash_path = ""

st.title("🗂️ 多源智能媒体去重平台 v5.0")
# 明确增加作者署名与频道口号
st.markdown("**作者**：芯无旁骛 | **理念**：学新知，提认知，不内卷")
st.divider()

# --- 交互界面区 ---
with st.container():
    st.subheader("1. 设定扫描数据源")
    
    col_btn1, col_text1 = st.columns([1, 4])
    with col_btn1:
        st.write(" ") # 占位对齐
        st.write(" ")
        if st.button("📁 弹窗选择目标文件夹", use_container_width=True):
            selected = select_folder()
            if selected and selected not in st.session_state.input_paths:
                if len(st.session_state.input_paths) < 10:
                    st.session_state.input_paths.append(selected)
                else:
                    st.toast("最多只能添加10个路径！", icon="⚠️")
        
        if st.button("🗑️ 清空已选路径", use_container_width=True):
            st.session_state.input_paths = []

    with col_text1:
        # 将列表转换为字符串显示在文本框，用户也可以手动修改
        paths_str = "\n".join(st.session_state.input_paths)
        edited_paths = st.text_area(
            "需要扫描的文件/文件夹路径 (可手动输入或修改，每行一个，最多10个):", 
            value=paths_str,
            height=130
        )
        # 同步手动输入的内容到状态中
        st.session_state.input_paths = [p.strip() for p in edited_paths.split('\n') if p.strip()]

    st.subheader("2. 设定回收站与去重规则")
    
    col_btn2, col_text2 = st.columns([1, 4])
    with col_btn2:
        st.write(" ")
        st.write(" ")
        if st.button("📂 弹窗选择回收站位置", use_container_width=True):
            trash_selected = select_folder()
            if trash_selected:
                st.session_state.trash_path = trash_selected
    
    with col_text2:
        trash_input = st.text_input(
            "指定回收站存放路径 (将在此创建 DEDUP_TRASH):", 
            value=st.session_state.trash_path,
            placeholder="例如: D:/Cleaned_Files"
        )
        st.session_state.trash_path = trash_input.strip()

    # 核心逻辑开关
    match_filename = st.checkbox("🔒 严格模式：必须【文件名相同】且【内容相同】才视为重复")

# --- 执行逻辑区 ---
if st.button("🚀 开始多源联合去重", type="primary"):
    raw_paths = st.session_state.input_paths
    custom_trash_path = st.session_state.trash_path
    
    if not raw_paths:
        st.error("❌ 请至少添加一个有效的文件或文件夹路径。")
    elif len(raw_paths) > 10:
        st.error(f"❌ 路径数量超限！当前输入了 {len(raw_paths)} 个，最多 10 个。")
    elif not custom_trash_path or not os.path.exists(custom_trash_path):
        st.error("❌ 回收站目标路径无效或未选择，请检查。")
    else:
        valid_paths = [p for p in raw_paths if os.path.exists(p)]
        if len(valid_paths) != len(raw_paths):
            st.warning("⚠️ 部分输入路径不存在，已自动过滤。")

        trash_bin_dir = os.path.join(custom_trash_path, "DEDUP_TRASH")
        if not os.path.exists(trash_bin_dir):
            os.makedirs(trash_bin_dir)

        # 构建全局索引
        st.write("📂 正在合并并建立全局文件索引...")
        all_files = []
        for path in valid_paths:
            if os.path.isfile(path):
                all_files.append(path)
            else:
                for root, _, files in os.walk(path):
                    if "DEDUP_TRASH" in root: continue
                    for f in files:
                        all_files.append(os.path.join(root, f))
        
        all_files = list(set(all_files))
        total_files = len(all_files)
        
        if total_files == 0:
            st.info("未在指定路径下找到任何文件。")
            st.stop()

        # 计算指纹
        st.write(f"🔍 发现 {total_files} 个文件，开始特征分析...")
        duplicates = defaultdict(list)
        progress_bar = st.progress(0)
        status = st.empty()
        
        for idx, filepath in enumerate(all_files):
            file_hash = get_file_hash(filepath)
            if file_hash:
                if match_filename:
                    group_key = (os.path.basename(filepath), file_hash)
                else:
                    group_key = file_hash
                duplicates[group_key].append(filepath)
                
            if idx % 5 == 0 or idx == total_files - 1:
                progress_bar.progress((idx + 1) / total_files)
                status.text(f"特征提取进度: {idx+1}/{total_files}")

        # 归档清理
        st.divider()
        st.write("🧹 正在执行联合归档...")
        
        group_count = 0
        moved_count = 0
        
        for key, paths in duplicates.items():
            if len(paths) > 1:
                group_count += 1
                # 默认保留路径较短的作为母本
                paths.sort(key=len)
                to_keep = paths[0]
                to_move = paths[1:]
                
                for p in to_move:
                    try:
                        src = '\\\\?\\' + os.path.abspath(p) if os.name == 'nt' else p
                        base_name = os.path.basename(p)
                        dst = os.path.join(trash_bin_dir, base_name)
                        
                        if os.path.exists(dst):
                            name, ext = os.path.splitext(base_name)
                            dst = os.path.join(trash_bin_dir, f"{name}_{int(time.time()*1000)}{ext}")
                            
                        shutil.move(src, dst)
                        moved_count += 1
                    except Exception as e:
                        st.error(f"移动失败: {p} | 错误信息: {e}")

        # 数据报告
        st.success("✅ 联合去重任务圆满完成！")
        c1, c2, c3 = st.columns(3)
        c1.metric("处理总文件数", f"{total_files} 个")
        c2.metric("识别到重复组", f"{group_count} 组")
        c3.metric("安全转移文件", f"{moved_count} 个")
        
        st.info(f"📂 重复文件已转移至: **{trash_bin_dir}**")
        st.balloons()