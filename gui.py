"""Tkinter desktop UI for editing a speech cut plan."""
import dataclasses
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from editor import binpath, probe, detect, export, save_plan, load_plan, source_path, Span, intervals, PRESETS, AnalysisCancelled, normalize_spans, select_all_suspects, copy_spans, interval_match
from runtime_support import (APP_VERSION, MODELS, PRESET_LABELS, LANGUAGES, device_labels,
    load_settings, save_settings, validated_settings, WindowETA, ExportETA, EXPORT_ENCODER_LABELS, EXPORT_STRATEGY_LABELS, recommendation_hardware, recommend_model, model_labels)

class Editor:
    def __init__(self,root):
        self.root=root; self.root.title(f"ASMR 自动剪辑助手 · {APP_VERSION}")
        self.root.geometry("1180x850"); self.root.minsize(1040,700)
        self.source=None; self.media=None; self.spans=[]; self.busy=False; self.player=None; self.cancel_event=None; self.cancellable=False; self.close_pending=False; self.task_kind=None
        self.queue=queue.Queue(); self.eta=WindowETA(); self.export_eta=ExportETA(); self.bulk_snapshot=None;self.bulk_view=None
        self.settings=load_settings(); self.settings_after=None
        self.device_labels=device_labels()
        self.device_keys={label:key for key,label in self.device_labels.items()}
        self.preset_keys={label:key for key,label in PRESET_LABELS.items()}
        self.recommend_hw={"cpu":"","ram":None,"available_ram":None,"gpus":[],"visible":None}
        self._updating_recommendation=False
        self.model_labels=model_labels(recommend_model(self.settings["device"],self.recommend_hw))
        self.model_keys={label:key for key,label in self.model_labels.items()}
        self.encoder_keys={label:key for key,label in EXPORT_ENCODER_LABELS.items()}
        self.strategy_keys={label:key for key,label in EXPORT_STRATEGY_LABELS.items()}
        s=ttk.Style(); s.configure("Title.TLabel",font=("Microsoft YaHei UI",18,"bold")); s.configure("TButton",padding=5)
        main=ttk.Frame(root,padding=16); main.pack(fill="both",expand=True)
        ttk.Label(main,text=f"ASMR 自动剪辑助手 · {APP_VERSION}",style="Title.TLabel").pack(anchor="w")
        ttk.Label(main,text="保留原始 ASMR 音效，剪去有说话或耳语的时间段。所有识别和导出在本机运行。").pack(anchor="w",pady=(3,12))
        top=ttk.Frame(main); top.pack(fill="x")
        self.file_label=ttk.Label(top,text="未选择源文件",wraplength=690); self.file_label.pack(side="left",fill="x",expand=True)
        self.buttons=[]
        self.button(top,"选择音视频文件",self.open_source).pack(side="right")
        box=ttk.LabelFrame(main,text=" 识别设置 ",padding=10); box.pack(fill="x",pady=(10,8))
        self.preset=tk.StringVar(value=PRESET_LABELS[self.settings["preset"]]); self.model=tk.StringVar(value=self.model_labels[self.settings["model"]])
        self.device=tk.StringVar(value=self.device_labels[self.settings["device"]]); self.lang=tk.StringVar(value=self.settings["language"])
        self.pre=tk.StringVar(value=str(self.settings["pre"])); self.post=tk.StringVar(value=str(self.settings["post"]))
        self.preserve_mouth=tk.BooleanVar(value=self.settings["preserve_mouth"])
        self.entries=[]
        for col,(title,var,values,width) in enumerate([
                ("严格度",self.preset,list(PRESET_LABELS.values()),21),("模型",self.model,list(self.model_labels.values()),24),
                ("设备",self.device,list(self.device_labels.values()),42),("语言",self.lang,LANGUAGES,12)]):
            ttk.Label(box,text=title).grid(row=0,column=col,sticky="w",padx=5)
            cb=ttk.Combobox(box,textvariable=var,values=values,state="readonly",width=width); cb.grid(row=1,column=col,sticky="ew",padx=5); self.entries.append(cb)
            if var is self.model:self.model_choice=cb
        box.columnconfigure(2,weight=1)
        for col,(title,var) in enumerate([("前缓冲（秒）",self.pre),("后缓冲（秒）",self.post)]):
            ttk.Label(box,text=title).grid(row=2,column=col,sticky="w",padx=5,pady=(5,0))
            entry=ttk.Entry(box,textvariable=var,width=12); entry.grid(row=3,column=col,sticky="w",padx=5); self.entries.append(entry)
        controls=ttk.Frame(box); controls.grid(row=3,column=2,columnspan=2,sticky="w",padx=5)
        self.button(controls,"开始识别",self.analyze).pack(side="left",padx=(0,8))
        self.cancel_button=ttk.Button(controls,text="中断识别",command=self.request_cancel,state="disabled")
        self.cancel_button.pack(side="left")
        ttk.Checkbutton(controls,text="保留口腔音（实验）",variable=self.preserve_mouth).pack(side="left",padx=(14,0))
        ttk.Label(box,text="极严格会多剪；启用保留口腔音则仅优先剪除强语言证据，将 VAD-only、哈姆/弱文本等留灰待复核。",foreground="#964800",wraplength=1050).grid(row=4,column=0,columnspan=4,sticky="w",pady=(6,0))
        self.settings_info=tk.StringVar(value="设置自动保存（仅参数，不保存素材路径）")
        ttk.Label(box,textvariable=self.settings_info).grid(row=5,column=0,columnspan=4,sticky="w",pady=(3,0))
        listbox=ttk.Frame(main); listbox.pack(fill="both",expand=True)
        cols=("cut","start","end","reason")
        self.tree=ttk.Treeview(listbox,columns=cols,show="headings",selectmode="extended")
        for col,title,width in zip(cols,["剪除？","起点（秒）","终点（秒）","依据"],[80,115,115,470]):
            self.tree.heading(col,text=title); self.tree.column(col,width=width,anchor="w",stretch=col=="reason")
        self.tree.tag_configure("uncertain",foreground="#777777")
        self.tree.pack(side="left",fill="both",expand=True)
        scroll=ttk.Scrollbar(listbox,orient="vertical",command=self.tree.yview); scroll.pack(side="right",fill="y"); self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<Double-1>",lambda e:self.toggle())
        actions=ttk.Frame(main); actions.pack(fill="x",pady=(8,2))
        for title,cmd in [("切换剪除/保留",self.toggle),("试听选中",self.preview),("编辑/新增区间",self.edit),("移除选中",self.delete),("全选疑似",self.select_suspects),("保存计划",self.save),("加载计划",self.load)]:
            self.button(actions,title,cmd).pack(side="left",padx=(0,6))
        self.undo_button=ttk.Button(actions,text="撤销全选",command=self.undo_select_suspects,state="disabled");self.undo_button.pack(side="left",padx=(0,6))
        bottom=ttk.Frame(main); bottom.pack(fill="x",pady=(6,0))
        self.stats=ttk.Label(bottom,text="等待文件"); self.stats.pack(anchor="w")
        exportbar=ttk.Frame(main);exportbar.pack(fill="x",pady=(4,0))
        self.fade=tk.StringVar(value=str(self.settings["fade"]))
        self.encoder=tk.StringVar(value=EXPORT_ENCODER_LABELS[self.settings["export_encoder"]])
        self.strategy=tk.StringVar(value=EXPORT_STRATEGY_LABELS[self.settings["export_strategy"]])
        ttk.Label(exportbar,text="视频导出编码器").pack(side="left")
        ttk.Combobox(exportbar,textvariable=self.encoder,values=list(EXPORT_ENCODER_LABELS.values()),state="readonly",width=35).pack(side="left",padx=6)
        ttk.Label(exportbar,text="处理策略").pack(side="left",padx=(8,0))
        ttk.Combobox(exportbar,textvariable=self.strategy,values=list(EXPORT_STRATEGY_LABELS.values()),state="readonly",width=28).pack(side="left",padx=6)
        ttk.Entry(exportbar,textvariable=self.fade,width=7).pack(side="right",padx=5); ttk.Label(exportbar,text="淡化秒数").pack(side="right")
        exportactions=ttk.Frame(main);exportactions.pack(fill="x",pady=(4,0))
        self.button(exportactions,"导出成品 + CSV",self.do_export).pack(side="right")
        self.export_cancel_button=ttk.Button(exportactions,text="中断导出",command=self.request_cancel,state="disabled")
        self.export_cancel_button.pack(side="right",padx=(0,6))
        self.strategy_info=tk.StringVar(value="导出策略：尚未开始")
        ttk.Label(exportactions,textvariable=self.strategy_info,wraplength=760).pack(side="left",fill="x",expand=True)
        self.encoder_info=tk.StringVar(value="导出编码器：尚未开始")
        ttk.Label(main,textvariable=self.encoder_info,wraplength=1090,foreground="#9a4100").pack(fill="x",anchor="w",pady=(3,0))
        self.device_info=tk.StringVar(value="设备：尚未识别")
        ttk.Label(main,textvariable=self.device_info,wraplength=950,foreground="#9a4100").pack(fill="x",anchor="w",pady=(6,0))
        self.eta_info=tk.StringVar(value="预计剩余：等待开始识别")
        ttk.Label(main,textvariable=self.eta_info,wraplength=1060,foreground="#245b8d").pack(fill="x",anchor="w",pady=(4,0))
        self.status=tk.StringVar(value="就绪")
        ttk.Label(main,textvariable=self.status,wraplength=1060).pack(fill="x",anchor="w",pady=(4,0))
        for var in (self.preset,self.model,self.device,self.lang,self.pre,self.post,self.fade,self.encoder,self.strategy,self.preserve_mouth):
            var.trace_add("write",self.schedule_settings_save)
        self.device.trace_add("write",self.update_model_recommendation)
        self.root.protocol("WM_DELETE_WINDOW",self.close);self.root.after(100,self.pump)
        # Only reads machine hardware. No model load/inference/download.
        def probe_recommendation():
            try:self.queue.put(("hardware_recommendation",recommendation_hardware()))
            except Exception:
                self.queue.put(("hardware_recommendation",self.recommend_hw))
        threading.Thread(target=probe_recommendation,daemon=True).start()
    def button(self,parent,title,cmd):
        b=ttk.Button(parent,text=title,command=cmd); self.buttons.append(b); return b
    def selected_model_id(self):
        return self.model_keys.get(self.model.get(),self.settings["model"])
    def update_model_recommendation(self,*_):
        # Re-label only. Preserve the currently selected canonical model even
        # when the user changes CPU/CUDA/auto or hardware probe finishes.
        current=self.selected_model_id()
        rec=recommend_model(self.device_keys.get(self.device.get(),"auto"),self.recommend_hw)
        self.model_labels=model_labels(rec)
        self.model_keys={label:key for key,label in self.model_labels.items()}
        self._updating_recommendation=True
        try:
            self.model_choice.configure(values=list(self.model_labels.values()))
            self.model.set(self.model_labels[current])
        finally:self._updating_recommendation=False
        return rec
    def schedule_settings_save(self,*_):
        if self._updating_recommendation:return
        if self.settings_after is not None:self.root.after_cancel(self.settings_after)
        self.settings_after=self.root.after(350,self.persist_settings)
    def persist_settings(self):
        if self.settings_after is not None:
            self.root.after_cancel(self.settings_after);self.settings_after=None
        values=validated_settings({
            "model":self.selected_model_id(),"preset":self.preset_keys.get(self.preset.get()),
            "device":self.device_keys.get(self.device.get()),"language":self.lang.get(),
            "pre":self.pre.get(),"post":self.post.get(),"fade":self.fade.get(),
            "export_encoder":self.encoder_keys.get(self.encoder.get()),"export_strategy":self.strategy_keys.get(self.strategy.get()),"preserve_mouth":self.preserve_mouth.get()
        },fallback=self.settings)
        try:
            self.settings=save_settings(values)
            self.settings_info.set("设置已自动保存（仅参数）")
        except OSError as e:
            self.settings_info.set(f"设置保存失败，不影响剪辑：{e}")
    def update_undo(self):
        self.undo_button.configure(state="normal" if self.bulk_snapshot is not None and not self.busy else "disabled")
    def clear_bulk(self):
        self.bulk_snapshot=None;self.bulk_view=None;self.update_undo()
    def select_suspects(self):
        try:
            self.ensure()
            n=sum(not s.cut for s in self.spans)
            if not n:
                self.status.set("当前没有未选择的疑似区间。");return
            if not messagebox.askyesno("全选疑似",f"将当前 {n} 个未选候选也标为剪除（无需重新识别）。可能误剪非语言 ASMR。继续吗？"):return
            self.bulk_snapshot=copy_spans(self.spans)
            self.bulk_view=self.capture_view()
            self.spans=select_all_suspects(self.spans,self.media.duration)
            self.refresh_view(self.bulk_view);self.status.set("已全选疑似。可立即撤销，或继续手工编辑（后续编辑将结束本次撤销）。")
        except Exception as e:self.warn(e)
    def undo_select_suspects(self):
        if self.busy or self.bulk_snapshot is None:return
        view=getattr(self,"bulk_view",None)
        self.spans=copy_spans(self.bulk_snapshot);self.clear_bulk()
        self.refresh_view(view);self.status.set("已恢复全选前的候选区间、选择及手工调整。")
    def warn(self,e): messagebox.showerror("操作未完成",str(e),parent=self.root)
    def ensure(self):
        if self.busy: raise ValueError("任务运行中，请稍候。")
        if not self.source: raise ValueError("请先选择源文件。")
    def open_source(self):
        if self.busy:return
        p=filedialog.askopenfilename(filetypes=[("音视频","*.mp4 *.mkv *.flv *.mov *.webm *.ts *.wav *.mp3 *.m4a *.flac *.aac *.ogg"),("所有文件","*.*")])
        if not p:return
        try:
            m=probe(p)
            if self.spans and not messagebox.askyesno("打开新文件","当前识别计划将清空，继续吗？"):return
            self.stop_player()
            self.source=source_path(p); self.media=m; self.spans=[];self.clear_bulk();self.device_info.set("设备：尚未识别");self.eta_info.set("预计剩余：等待开始识别");self.encoder_info.set("导出编码器：尚未开始");self.strategy_info.set("导出策略：尚未开始")
            self.file_label.configure(text=f"{self.source.name} · {m.duration:.2f}s · {m.sample_rate} Hz · {m.channels}声道 · "+("视频" if m.video else "音频"))
            self.status.set("已打开；可以开始识别或手工添加区间。"); self.refresh()
        except Exception as e:self.warn(e)
    def capture_view(self):
        # Snapshot time ranges, not row numbers: normalization can merge/split them.
        tree=getattr(self,"tree",None)
        if tree is None or not self.spans:return None
        rows=[i for i in self.selected() if 0<=i<len(self.spans)]
        focus=tree.focus()
        fidx=int(focus) if str(focus).isdigit() and int(focus)<len(self.spans) else None
        frac=tree.yview()[0]
        top_idx=min(len(self.spans)-1,max(0,int(round(frac*len(self.spans)))))
        return {"anchors":[dataclasses.replace(self.spans[i]) for i in rows],
                "focus":dataclasses.replace(self.spans[fidx]) if fidx is not None else None,
                "visible":bool(focus and tree.bbox(focus)),
                "top":dataclasses.replace(self.spans[top_idx]),"fraction":frac}
    def restore_view(self,view):
        if not view or not self.spans:return
        tree=self.tree
        matched=sorted({i for a in view["anchors"] if (i:=interval_match(self.spans,a,a.cut)) is not None})
        fidx=interval_match(self.spans,view["focus"],view["focus"].cut) if view["focus"] is not None else None
        top=interval_match(self.spans,view["top"])
        tree.update_idletasks()
        tree.yview_moveto(top/len(self.spans) if top is not None else view["fraction"])
        if matched:tree.selection_set(*[str(i) for i in matched])
        if fidx is not None:
            tree.focus(str(fidx))
            if view["visible"] and not tree.bbox(str(fidx)):tree.see(str(fidx))
    def refresh_view(self,view):
        # Retains compatibility with callers refreshing a new file/plan without old selection.
        if view is None:self.refresh()
        else:self.refresh(view)
    def refresh(self,view=None):
        if self.media:self.spans=normalize_spans(self.spans,self.media.duration)
        else:self.spans.sort(key=lambda s:s.start)
        self.update_undo()
        self.tree.delete(*self.tree.get_children())
        for i,s in enumerate(self.spans):
            self.tree.insert("", "end",iid=str(i),values=("是" if s.cut else "否",f"{s.start:.3f}",f"{s.end:.3f}",s.reason),tags=() if s.cut else ("uncertain",))
        self.restore_view(view)
        if self.media:
            try:
                n=sum(b-a for a,b in intervals(self.spans,self.media)); msg=f"预计保留 {n:.1f}s / {self.media.duration:.1f}s"
            except ValueError:msg="警告：没有可保留片段"
            self.stats.configure(text=f"{len(self.spans)} 个候选，{sum(s.cut for s in self.spans)} 已选择 · {msg}")
    def selected(self):return [int(i) for i in self.tree.selection()]
    def toggle(self):
        if self.busy:return
        rows=self.selected()
        if not rows:return
        self.clear_bulk()
        for i in rows:self.spans[i].cut=not self.spans[i].cut
        view=self.capture_view()
        self.refresh_view(view)
    def delete(self):
        if self.busy:return
        rows=self.selected()
        if not rows:return
        view=self.capture_view()
        self.clear_bulk()
        for i in sorted(rows,reverse=True):self.spans.pop(i)
        self.refresh_view(view)
    def edit(self):
        try:self.ensure()
        except Exception as e:self.warn(e); return
        sel=self.selected(); i=sel[0] if len(sel)==1 else None
        s=self.spans[i] if i is not None else Span(0,min(1,self.media.duration),"手工",1.)
        win=tk.Toplevel(self.root); win.title("编辑剪除区间" if i is not None else "新增剪除区间"); win.transient(self.root); win.grab_set()
        a=tk.StringVar(value=f"{s.start:.3f}"); b=tk.StringVar(value=f"{s.end:.3f}"); enabled=tk.BooleanVar(value=s.cut)
        for row,(label,v) in enumerate([("起点（秒）",a),("终点（秒）",b)]):
            ttk.Label(win,text=label).grid(row=row,column=0,padx=12,pady=8); ttk.Entry(win,textvariable=v).grid(row=row,column=1,padx=12)
        ttk.Checkbutton(win,text="剪除该区间",variable=enabled).grid(row=2,column=0,columnspan=2)
        def apply():
            try:
                start,end=float(a.get()),float(b.get())
                if not 0<=start<end<=self.media.duration:raise ValueError("区间须在文件时长内且起点小于终点。")
                view=self.capture_view()
                self.clear_bulk()
                upd=Span(start,end,"手工调整",1.,enabled.get())
                if view is not None:
                    view["anchors"]=[dataclasses.replace(upd)]; view["focus"]=dataclasses.replace(upd);view["visible"]=True
                if i is None:self.spans.append(upd)
                else:self.spans[i]=upd
                self.refresh_view(view);win.destroy()
            except Exception as e:self.warn(e)
        ttk.Button(win,text="保存",command=apply).grid(row=3,column=0,columnspan=2,pady=10)
    def preview(self):
        try:
            self.ensure()
            rows=self.selected()
            if len(rows)!=1:raise ValueError("请选择一个区间试听。")
            s=self.spans[rows[0]]; a=max(0,s.start-.5); b=min(self.media.duration,s.end+.5)
            self.stop_player()
            cmd=[binpath("ffplay"),"-autoexit","-loglevel","error","-ss",f"{a:.3f}","-t",f"{b-a:.3f}",str(self.source)]
            if not self.media.video:cmd.insert(1,"-nodisp")
            self.player=subprocess.Popen(cmd)
        except Exception as e:self.warn(e)
    def stop_player(self):
        if self.player and self.player.poll() is None:self.player.terminate()
        self.player=None
    def start(self,work,on_done,kind="analysis"):
        self.busy=True; self.stop_player(); self.on_done=on_done; self.task_kind=kind
        self.cancellable=True; self.cancel_event=threading.Event();self.close_pending=False
        event=self.cancel_event
        analysis=kind=="analysis"
        self.eta.reset();self.export_eta.reset()
        self.eta_info.set("预计剩余：等待首个完整识别窗口完成" if analysis else "导出预计：等待实际编码器及 FFmpeg 进度")
        self.update_undo()
        self.cancel_button.configure(state="normal" if analysis else "disabled")
        self.export_cancel_button.configure(state="disabled" if analysis else "normal")
        for b in self.buttons:b.configure(state="disabled")
        def thread():
            try:
                value=work(lambda msg:self.queue.put(("progress",msg)),event,
                    lambda *values:self.queue.put(("timing" if analysis else "export_timing",(*values,time.monotonic()))))
                # Export's successful return means the complete pair was committed.
                # A cancel arriving after commit must never misreport success as cancellation.
                self.queue.put(("cancelled",None) if analysis and event.is_set() else ("done",value))
            except AnalysisCancelled:self.queue.put(("cancelled",None))
            except Exception as e:self.queue.put(("error",str(e)))
        threading.Thread(target=thread,daemon=True).start()
    def request_cancel(self):
        if not self.busy or not self.cancellable:return
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled")
        self.export_cancel_button.configure(state="disabled")
        self.eta_info.set("预计剩余：取消等待中（不再估时）")
        if self.task_kind=="analysis":
            self.status.set("已请求取消，正在等待当前下载/模型推理调用返回并清理临时文件；不会继续下一窗口。")
        else:
            self.status.set("已请求取消导出，正在停止当前 FFmpeg 并清理本任务临时文件。若已完成最终提交，则会正常显示成品。")
    def pump(self):
        try:
            while True:
                kind,v=self.queue.get_nowait()
                if kind=="progress":
                    if v.startswith("设备："):
                        self.device_info.set(v)
                        if self.task_kind=="analysis" and "CUDA" in v and "失败" in v:self.eta.reset()
                    if v.startswith("导出编码器："):
                        self.encoder_info.set(v)
                        if "失败" in v:self.export_eta.reset()
                    if v.startswith("导出策略：") or (v.startswith("分组") and "失败" in v):
                        self.strategy_info.set(v)
                    if not (self.cancellable and self.cancel_event and self.cancel_event.is_set()):
                        self.status.set(v)
                elif kind=="timing":
                    if self.task_kind=="analysis" and not self.cancel_event.is_set():self.eta.observe(*v)
                elif kind=="export_timing":
                    if self.task_kind=="export" and not self.cancel_event.is_set():self.export_eta.observe(*v)
                elif kind=="hardware_recommendation":
                    self.recommend_hw=v;self.update_model_recommendation()
                else:
                    was_analysis=self.task_kind=="analysis"
                    if kind=="done" and was_analysis and self.cancel_event.is_set():kind="cancelled"
                    self.busy=False;self.cancellable=False;self.task_kind=None
                    self.cancel_button.configure(state="disabled")
                    self.export_cancel_button.configure(state="disabled")
                    for b in self.buttons:b.configure(state="normal")
                    self.update_undo()
                    if kind=="error":
                        self.eta_info.set("预计剩余：任务已停止")
                        self.status.set("操作未完成，可调整后重试。");self.warn(v)
                    elif kind=="cancelled":
                        self.eta_info.set("预计剩余：已取消")
                        self.status.set("识别已取消；临时分析文件已清理，原素材和已下载模型保持不变。可重新选择设备。" if was_analysis else "导出已取消；临时片段已清理，未发布半成品。原素材和剪辑计划保持不变。")
                    else:
                        self.eta_info.set("预计剩余：0秒 · 识别完成" if was_analysis else "导出完成")
                        self.on_done(v)
                    if self.close_pending:
                        self.persist_settings();self.stop_player(); self.root.destroy(); return
        except queue.Empty:pass
        if self.busy and not self.cancel_event.is_set():
            if self.task_kind=="analysis":self.eta_info.set(self.eta.label())
            elif self.task_kind=="export":self.eta_info.set(self.export_eta.label())
        self.root.after(100,self.pump)
    def analyze(self):
        try:
            self.ensure()
            if self.spans and not messagebox.askyesno("重新识别","覆盖当前候选计划吗？"):return
            p,m=self.source,self.media
            preset=self.preset_keys[self.preset.get()]
            preserve=self.preserve_mouth.get()
            if preset=="extreme" and not preserve and not messagebox.askyesno("极严格识别","极严格将自动选择所有疑似语音区间，可能剪去部分呼吸、摩擦与敲击。继续吗？"):
                return
            params=(preset,self.selected_model_id(),self.device_keys[self.device.get()],None if self.lang.get()=="auto" else self.lang.get(),float(self.pre.get()),float(self.post.get()))
            self.persist_settings()
            self.device_info.set("设备：正在加载模型")
            self.start(lambda cb,event,timing:detect(p,m,*params,progress=cb,cancel=event,timing=timing,preserve_mouth=preserve),self.analyzed,kind="analysis")
        except Exception as e:self.warn(e)
    def analyzed(self,spans):
        self.spans=spans;self.clear_bulk();self.refresh();self.status.set("识别完成。双击切换，建议试听灰色候选和低声说话边界。")
    def save(self):
        try:
            self.ensure();p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("剪辑计划","*.json")])
            if p:save_plan(p,self.source,self.media,self.spans);self.status.set("已保存计划。")
        except Exception as e:self.warn(e)
    def load(self):
        try:
            self.ensure();p=filedialog.askopenfilename(filetypes=[("剪辑计划","*.json")])
            if p:
                spans=load_plan(p,self.source,self.media.duration);self.clear_bulk();self.spans=spans
                self.refresh();self.status.set("已加载并规范化计划，选中剪切总区间不变。")
        except Exception as e:self.warn(e)
    def do_export(self):
        try:
            self.ensure();keep=intervals(self.spans,self.media); fading=float(self.fade.get())
            ext=".mp4" if self.media.video else ".wav"
            out=filedialog.asksaveasfilename(initialfile=self.source.stem+"_no_talking"+ext,defaultextension=ext,filetypes=[("输出文件","*"+ext)])
            if not out:return
            p,m,ss=self.source,self.media,[dataclasses.replace(s) for s in self.spans]
            self.persist_settings()
            encoder=self.encoder_keys[self.encoder.get()]
            strategy=self.strategy_keys[self.strategy.get()]
            self.encoder_info.set("导出编码器：正在检测");self.strategy_info.set("导出策略：正在计算")
            self.start(lambda cb,event,timing:export(p,m,ss,out,fading,cb,encoder=encoder,timing=timing,strategy=strategy,cancel=event),self.exported,kind="export")
        except Exception as e:self.warn(e)
    def exported(self,value):
        length,p,report=value; self.status.set(f"导出完成：{p.name} · {length:.2f}s")
        messagebox.showinfo("剪辑完成",f"成品：{p}\n\n时间映射：{report}\n\n原文件未覆盖。",parent=self.root)
    def close(self):
        if self.busy:
            item="识别" if self.task_kind=="analysis" else "导出"
            if messagebox.askyesno(f"取消{item}并关闭",f"是否请求安全取消{item}，等待当前调用结束或 FFmpeg 停止、临时文件清理后关闭？"):
                self.close_pending=True;self.request_cancel()
            return
        self.persist_settings();self.stop_player();self.root.destroy()

def launch():
    root=tk.Tk(); Editor(root); root.mainloop()
if __name__=="__main__":launch()
