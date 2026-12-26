// PaperWords mouse selection affordance. Text stays in the reader until the badge is clicked.
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Automation.Text;
using System.Windows.Forms;
using Point = System.Drawing.Point;
using Cursor = System.Windows.Forms.Cursor;

// The WPS PDF canvas does not implement UIA TextPattern. Only the explicit
// click on our badge asks WPS to copy. Ignore stale data and unrelated owners.
static class WpsPdf {
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder text,int size);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Rect r);
    delegate bool WindowVisitor(IntPtr h,IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumWindows(WindowVisitor visit,IntPtr state);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr h);
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int left,top,right,bottom;}
    [DllImport("user32.dll")] static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] static extern IntPtr GetClipboardOwner();
    [DllImport("user32.dll")] static extern bool OpenClipboard(IntPtr h);
    [DllImport("user32.dll")] static extern bool CloseClipboard();
    [DllImport("user32.dll")] static extern IntPtr GetClipboardData(uint format);
    [DllImport("kernel32.dll")] static extern IntPtr GlobalLock(IntPtr data);
    [DllImport("kernel32.dll")] static extern bool GlobalUnlock(IntPtr data);
    [DllImport("kernel32.dll")] static extern UIntPtr GlobalSize(IntPtr data);
    internal static bool IsWps(IntPtr h){
        uint id;
        if(h==IntPtr.Zero || GetWindowThreadProcessId(h,out id)==0)return false;
        using(var proc=System.Diagnostics.Process.GetProcessById((int)id)){
            string name=proc.ProcessName.ToLowerInvariant();
            return name=="wps" || name=="wpspdf" || name=="wpsoffice";
        }
    }
    internal static string Document(IntPtr h,Point p){
        try{
            Rect r;
            if(h!=GetForegroundWindow() || !GetWindowRect(h,out r) ||
               p.Y<r.top+72 || p.Y>r.bottom-20 || p.X<r.left+20 || p.X>r.right-20)return "";
            var title=new StringBuilder(1024);
            if(GetWindowText(h,title,title.Capacity)==0)return "";
            var name=title.ToString();
            if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"\.pdf(?:\s*\*?\s*[-–—]\s*WPS\b|\s*\*?\s*$)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase) || !IsWps(h))return "";
            return name;
        }catch{return "";}
    }
    // WPS uses separate transient windows for its selection bar and shadow.
    // Measure their bounds without activating them or inspecting their text.
    internal static Rectangle Toolbar(IntPtr reader,Point p,int gap){
        var occupied=Rectangle.Empty;
        uint readerId;
        GetWindowThreadProcessId(reader,out readerId);
        EnumWindows(delegate(IntPtr h,IntPtr ignored){
            Rect r;
            if(h==reader || !IsWindowVisible(h) || !GetWindowRect(h,out r))return true;
            var box=Rectangle.FromLTRB(r.left,r.top,r.right,r.bottom);
            if(box.Width<60 || box.Height<16 || box.Height>gap*6 ||
               !Rectangle.Inflate(box,gap*3,gap*3).Contains(p))return true;
            uint id;
            GetWindowThreadProcessId(h,out id);
            try{if(id!=readerId && !IsWps(h))return true;}catch{return true;}
            occupied=occupied.IsEmpty?box:Rectangle.Union(occupied,box);
            return true;
        },IntPtr.Zero);
        return occupied;
    }
    internal static int Gap(IntPtr reader){
        try{return Math.Max(36,(int)GetDpiForWindow(reader)*36/96);}
        catch(EntryPointNotFoundException){return 36;}
    }
    // A WPS selection bar is wide and anchored at either end near the cursor.
    // Ignore ordinary tooltips and mouse movements over the middle of the bar.
    internal static bool Anchored(Rectangle bar,Point p,int gap){
        return bar.Width>=4*gap && bar.Height>=gap/2 &&
            (Math.Abs(p.X-bar.Left)<=2*gap || Math.Abs(p.X-bar.Right)<=2*gap) &&
            (Math.Abs(p.Y-bar.Top)<=2*gap || Math.Abs(p.Y-bar.Bottom)<=2*gap);
    }
    internal static Rectangle Area(IntPtr reader,Rectangle screen){
        Rect r;
        if(!GetWindowRect(reader,out r))return screen;
        var clipped=Rectangle.Intersect(screen,Rectangle.FromLTRB(r.left,r.top,r.right,r.bottom));
        return clipped.Width>=100 && clipped.Height>=300 ? clipped : screen;
    }
    internal static Point Place(Point p,Rectangle area,Rectangle bar,int gap){
        const int size=36;
        int margin=gap/3;
        int x=Math.Max(area.Left+6,Math.Min(p.X-size/2,area.Right-size-6));
        // If the toolbar is still being created, reserve room for both rows.
        int below=p.Y+(bar.IsEmpty?3*gap:gap);
        int above=p.Y-(bar.IsEmpty?3*gap:gap)-size;
        if(!bar.IsEmpty && x<bar.Right+margin && x+size>bar.Left-margin){
            if(bar.Bottom+margin>below && bar.Top-margin<below+size)below=bar.Bottom+margin;
            if(bar.Top-margin<above+size && bar.Bottom+margin>above)above=bar.Top-margin-size;
        }
        bool fitsBelow=below+size<=area.Bottom-6, fitsAbove=above>=area.Top+6;
        if(fitsBelow && (!fitsAbove || below-p.Y<=p.Y-above-size))return new Point(x,below);
        if(fitsAbove)return new Point(x,above);
        // A short window at high scaling can have less than three gaps available.
        return new Point(x,p.Y-area.Top>area.Bottom-p.Y ? area.Top+6 : area.Bottom-size-6);
    }
    internal static string Copy(IntPtr h,Point p,string title){
        if(title.Length==0 || Document(h,p)!=title || Control.ModifierKeys!=Keys.None)return "";
        uint seq=GetClipboardSequenceNumber();
        if(h!=GetForegroundWindow())return "";
        SendKeys.SendWait("^c");
        for(int i=0;i<45;i++){
            Thread.Sleep(20);
            if(h!=GetForegroundWindow())return "";
            if(GetClipboardSequenceNumber()==seq || !OpenClipboard(IntPtr.Zero))continue;
            try{
                if(!IsWps(GetClipboardOwner()) || Document(h,p)!=title)return "";
                var data=GetClipboardData(13); // CF_UNICODETEXT
                if(data==IntPtr.Zero)continue;
                var ptr=GlobalLock(data);
                if(ptr==IntPtr.Zero)continue;
                try{
                    int size=(int)Math.Min(1502UL,GlobalSize(data).ToUInt64()/2);
                    string value=Marshal.PtrToStringUni(ptr,size);
                    int end=value.IndexOf('\0');
                    if(end>0 && end<=1500)return value.Substring(0,end).Trim();
                    return "";
                }finally{GlobalUnlock(data);}
            }finally{CloseClipboard();}
        }
        return "";
    }
}

sealed class SelectionBadge : Form {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr handle, out uint id);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern uint GetDoubleClickTime();
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd,IntPtr after,int x,int y,int w,int h,uint flags);
    readonly uint parent;
    readonly int button;
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    bool down, doubleClick, reading, working;
    int lastPress, serial, shown, released, nextLayout, radius=240;
    int movedAt;
    bool checkOnRest;
    Rectangle lastBar;
    IntPtr checkedWindow;
    bool wpsWindow;
    Point start, end, previous, lastClick;
    string pdf="";
    IntPtr window;
    int Now { get { return Environment.TickCount; } }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get { var cp=base.CreateParams; cp.ExStyle |= 0x08000080; return cp; }
    }
    protected override void WndProc(ref Message m) {
        if (m.Msg==0x21) { m.Result=new IntPtr(3); return; } // MA_NOACTIVATE
        base.WndProc(ref m);
    }
    SelectionBadge(uint owner) {
        parent=owner;
        button=SystemInformation.MouseButtonsSwapped ? 2 : 1;
        Text="PaperWords · 选词查词";
        FormBorderStyle=FormBorderStyle.None; ShowInTaskbar=false; TopMost=true;
        StartPosition=FormStartPosition.Manual;
        AutoScaleMode=AutoScaleMode.None;
        MinimumSize=new Size(1,1);
        BackColor=Color.FromArgb(105,60,70);
        ClientSize=new Size(36,36);
        var curve=new System.Drawing.Drawing2D.GraphicsPath();
        curve.AddArc(0,0,16,16,180,90); curve.AddArc(20,0,16,16,270,90);
        curve.AddArc(20,20,16,16,0,90); curve.AddArc(0,20,16,16,90,90);
        curve.CloseFigure(); Region=new Region(curve);
        BackgroundImage=Image.FromFile(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"art","logo.png"));
        BackgroundImageLayout=ImageLayout.Stretch;
        Cursor=Cursors.Hand;
        lastPress=unchecked(Now-2000);
        previous=Cursor.Position;
        released=unchecked(Now-2000);
        timer.Interval=16; timer.Tick+=Tick; timer.Start();
        var handle=Handle;
        // The pipe closes even if the dictionary exits unexpectedly.
        var watcher=new Thread(delegate() {
            try { Console.ReadLine(); } catch {}
            try { BeginInvoke(new Action(Application.Exit)); } catch {}
        });
        watcher.IsBackground=true; watcher.Start();
    }
    static int Distance(Point a,Point b) { return Math.Max(Math.Abs(a.X-b.X),Math.Abs(a.Y-b.Y)); }
    // Windows can miss both button samples on a very fast drag. Check once
    // after the pointer stops, only accepting a newly positioned WPS bar.
    void CheckRest(IntPtr foreground,Point p){
        if(foreground==IntPtr.Zero || working || Now-released<300)return;
        if(foreground!=checkedWindow){
            checkedWindow=foreground;
            lastBar=Rectangle.Empty;
            try{wpsWindow=WpsPdf.IsWps(foreground);}catch{wpsWindow=false;}
        }
        if(!wpsWindow || (Visible && Bounds.Contains(p)))return;
        string title=WpsPdf.Document(foreground,p);
        if(title.Length==0)return;
        int gap=WpsPdf.Gap(foreground);
        var bar=WpsPdf.Toolbar(foreground,p,gap);
        if(!WpsPdf.Anchored(bar,p,gap) || bar==lastBar)return;
        Hide();serial++;
        window=foreground;pdf=title;end=p;
        Present(end,true);
    }
    void Tick(object sender,EventArgs args) {
        if(reading) return;
        var foreground=GetForegroundWindow();
        int state=GetAsyncKeyState(button);
        bool pressed=(state&0x8000)!=0;
        Point p=Cursor.Position, prior=previous;
        previous=p;
        if(pressed || down || (state&1)!=0)checkOnRest=false;
        else if(p!=prior){checkOnRest=true;movedAt=Now;}
        else if(checkOnRest && Now-movedAt>=260){
            checkOnRest=false;
            CheckRest(foreground,p);
        }
        if(Visible && ((foreground!=window && foreground!=Handle) || Now-shown>9000 || Distance(end,p)>radius)) Hide();
        if(Visible && !pressed && pdf.Length!=0 && nextLayout>0 && Now-shown>=nextLayout){
            // Some versions finish animating after mouse-up. Move only on collision.
            nextLayout=nextLayout==180 ? 530 : 0;
            var gap=WpsPdf.Gap(window);
            var bar=WpsPdf.Toolbar(window,end,gap);
            if(!bar.IsEmpty && Rectangle.Inflate(bar,gap/3,gap/3).IntersectsWith(Bounds)){
                var area=WpsPdf.Area(window,Screen.FromPoint(end).WorkingArea);
                var adjusted=WpsPdf.Place(end,area,bar,gap);
                SetWindowPos(Handle,new IntPtr(-1),adjusted.X,adjusted.Y,36,36,0x10);
            }
        }
        if(!pressed && !down && (state&1)!=0){
            if(Visible && Bounds.Contains(p))return;
            Hide(); serial++;
            doubleClick=foreground==window && Now-lastPress<GetDoubleClickTime() && Distance(lastClick,p)<7;
            lastClick=p;
            window=foreground; start=prior; lastPress=Now; down=true;
        }
        if(pressed==down) return;
        down=pressed;
        if(pressed){
            if(Visible && Bounds.Contains(p)){ down=false; return; }
            Hide(); serial++;
            doubleClick=foreground==window && Now-lastPress<GetDoubleClickTime() && Distance(lastClick,p)<7;
            lastClick=p;
            // A quick move before pressing is not part of the selection.
            window=foreground; start=p; lastPress=Now;
            return;
        }
        if(window==IntPtr.Zero || foreground!=window) return;
        uint pid;
        GetWindowThreadProcessId(window,out pid);
        if(pid==parent || pid==0) return;
        end=p; released=Now;
        pdf=WpsPdf.Document(window,p);
        if(pdf.Length!=0){
            // A quick drag can begin and end between samples. In that case
            // require a visible WPS selection toolbar before showing anything.
            bool gesture=doubleClick || (Math.Abs(p.X-start.X)>=5 && Math.Abs(p.Y-start.Y)<=120);
            int ticket=serial;
            var delay=new System.Windows.Forms.Timer{Interval=220};
            delay.Tick+=delegate {
                delay.Stop();delay.Dispose();
                if(ticket==serial && !down && !reading && Distance(end,Cursor.Position)<160 &&
                   pdf.Length!=0 && pdf==WpsPdf.Document(window,end))Present(end,!gesture);
            };
            delay.Start();
            return;
        }
        if(!working && (doubleClick || Distance(p,start)>=5))Check(false);
    }
    void Present(Point point,bool requireToolbar=false){
        var box=Screen.FromPoint(point).WorkingArea;
        if(pdf.Length!=0){
            var gap=WpsPdf.Gap(window);
            var bar=WpsPdf.Toolbar(window,point,gap);
            if(requireToolbar && !WpsPdf.Anchored(bar,point,gap))return;
            lastBar=bar;
            Location=WpsPdf.Place(point,WpsPdf.Area(window,box),bar,gap);
            radius=Math.Max(240,gap*4+60);
            nextLayout=180;
        }else{
            radius=240;
            int x=point.X+12,y=point.Y+16;
            if(x+36>box.Right)x=point.X-48;
            if(y+36>box.Bottom){x=point.X-48;y=point.Y-60;}
            Location=new Point(Math.Max(box.Left,x),Math.Max(box.Top,y));
        }
        shown=Now;Show();
        SetWindowPos(Handle,new IntPtr(-1),Location.X,Location.Y,36,36,0x10);
    }
    void Publish(Point point,string text,string context){
        Console.WriteLine("{0}\t{1}\t{2}\t{3}",point.X,point.Y,
            Convert.ToBase64String(Encoding.UTF8.GetBytes(text)),
            Convert.ToBase64String(Encoding.UTF8.GetBytes(context)));
        Console.Out.Flush();
    }
    static TextPatternRange Selection(IntPtr hwnd,Point p) {
        if(hwnd!=GetForegroundWindow())return null;
        var focused=AutomationElement.FocusedElement;
        if(focused==null || focused.Current.IsPassword)return null;
        var hit=AutomationElement.FromPoint(new System.Windows.Point(p.X,p.Y));
        if(hit==null || hit.Current.IsPassword)return null;
        uint pid;
        GetWindowThreadProcessId(hwnd,out pid);
        foreach(var leaf in new[]{hit,focused}){
            var el=leaf;
            for(int i=0;i<10 && el!=null;i++){
                if(el.Current.IsPassword)return null;
                if(el.Current.ProcessId!=pid && el.Current.ProcessId!=hit.Current.ProcessId)break;
                object value;
                if(el.TryGetCurrentPattern(TextPattern.Pattern,out value)){
                    var ranges=((TextPattern)value).GetSelection();
                    if(ranges.Length==1){
                        var r=ranges[0];
                        if(r.CompareEndpoints(TextPatternRangeEndpoint.Start,r,TextPatternRangeEndpoint.End)!=0){
                            foreach(var rect in r.GetBoundingRectangles()){
                                rect.Inflate(35,22);
                                if(rect.Contains(p.X,p.Y))return r;
                            }
                        }
                    }
                }
                el=TreeWalker.ControlViewWalker.GetParent(el);
            }
        }
        return null;
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        base.OnMouseUp(e);
        if(e.Button!=MouseButtons.Left || !ClientRectangle.Contains(e.Location) || (working && pdf.Length==0))return;
        // Some accessibility tools can explicitly activate a non-activating window.
        // Only hand focus back when this badge itself received it.
        reading=true;
        if(GetForegroundWindow()==Handle)SetForegroundWindow(window);
        Hide();
        if(pdf.Length!=0){
            BeginInvoke(new Action(delegate {
                string word="";
                try{word=WpsPdf.Copy(window,end,pdf);}catch{}
                reading=false;
                if(window==GetForegroundWindow())Publish(end,word,"");
            }));
        }else Check(true);
    }
    void Check(bool read){
        int token=serial;
        var point=end;
        var target=window;
        working=true;
        ThreadPool.QueueUserWorkItem(delegate {
            bool ok=false;
            string text="",context="";
            try {
                if(!read)Thread.Sleep(115);
                var range=Selection(target,point);
                ok=range!=null;
                if(ok && read && target==GetForegroundWindow()){
                    text=range.GetText(1501);
                    if(text.Length<=100){
                        // Paragraph can mean the whole document. Keep the exact
                        // selection boundary even for repeated terms.
                        var before=range.Clone();
                        before.MoveEndpointByRange(TextPatternRangeEndpoint.End,range,TextPatternRangeEndpoint.Start);
                        before.MoveEndpointByUnit(TextPatternRangeEndpoint.Start,TextUnit.Character,-650);
                        var after=range.Clone();
                        after.MoveEndpointByRange(TextPatternRangeEndpoint.Start,range,TextPatternRangeEndpoint.End);
                        after.MoveEndpointByUnit(TextPatternRangeEndpoint.End,TextUnit.Character,650);
                        context=before.GetText(700)+"\0"+after.GetText(700);
                    }
                }
            } catch {}
            try { BeginInvoke(new Action(delegate {
                working=false;
                if(read)reading=false;
                if(token!=serial || target!=GetForegroundWindow())return;
                if(read){
                    Publish(point,text,context);
                }else if(ok && !down && Now-released<1800 && Distance(point,Cursor.Position)<150){
                    Present(point);
                }
            })); }catch{}
        });
    }
    [STAThread] static void Main(string[] args){
        if(args.Length!=1)return;
        SetProcessDPIAware();
        using(var badge=new SelectionBadge(uint.Parse(args[0]))) Application.Run();
    }
}
