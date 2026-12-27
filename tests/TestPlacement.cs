using System;
using System.Drawing;
using System.Collections.Generic;
class TestPlacement{
    static PdfLine.Token Word(string word,int x,int width,int y=100){
        return new PdfLine.Token(word,new Rectangle(x,y,width,16));
    }
    static void Check(string actual,string expected){
        if(actual!=expected)throw new Exception("Unexpected context: "+actual);
    }
    static void TestContext(){
        var line=new List<PdfLine.Token>{
            Word("The",10,28),Word("linear",44,50),Word("regression",100,80),
            Word("worked.",187,48),Word("Other",300,45),Word("column.",352,56)
        };
        var lines=new[]{line};
        Check(PdfLine.MatchLine(lines,new Point(181,106),"regression"),"\x01The linear \0 worked.");
        Check(PdfLine.MatchLine(lines,new Point(44,101),"linear regression"),"\x01The \0 worked.");
        Check(PdfLine.MatchLine(lines,new Point(231,109),"worked"),"\x01The linear regression \0.");
        Check(PdfLine.MatchLine(lines,new Point(181,106),"regress"),"");
        Check(PdfLine.MatchLine(lines,new Point(181,156),"regression"),"");
        Check(PdfLine.MatchLine(lines,new Point(392,102),"regression"),"");
        Check(PdfLine.MatchLine(lines,new Point(352,102),"column"),"");
        Check(PdfLine.MatchLine(new[]{line,line},new Point(181,106),"regression"),"");
        line[3]=Word("regression.",187,80);
        Check(PdfLine.MatchLine(lines,new Point(183,105),"regression"),"");
        Check(PdfLine.MatchLine(lines,new Point(264,105),"regression"),"\x01The linear regression \0.");
        Console.WriteLine("Passed WPS context anchoring and ambiguity checks.");
    }
#if PW_OCR
    // Optional integration check using synthetic text only. Requires an OCR language.
    static void TestOcr(){
        using(var b=new Bitmap(1050,100))
        using(var font=new Font("Arial",20)){
            using(var g=Graphics.FromImage(b)){
                g.Clear(Color.White);
                g.FillRectangle(Brushes.LightBlue,257,39,122,35);
                g.DrawString("We fitted a linear regression model.",font,Brushes.Black,new PointF(45,40));
            }
            string result=PdfLine.ReadBitmap(b,new Point(320,59),"regression");
            if(!result.StartsWith("\x01") || !result.Contains("linear \0 model"))
                throw new Exception("OCR did not find the selected word: "+result);
            Console.WriteLine("Passed synthetic Windows OCR integration check.");
        }
    }
#endif
    static void Main(string[] args){
        TestContext();
#if PW_OCR
        if(Array.IndexOf(args,"--ocr")>=0)TestOcr();
#endif
        int count=0;
        foreach(var area in new[]{new Rectangle(0,0,1360,1352),new Rectangle(-1920,0,1920,1040),new Rectangle(251,64,680,560)})
        foreach(int gap in new[]{36,45,54,72,90,108})
        foreach(int dx in new[]{22,53,153,area.Width/2,area.Width-24})
        foreach(int dy in new[]{73,152,area.Height/2,area.Height-32})
        foreach(int side in new[]{1,-1})
        foreach(int shift in new[]{-80,-26,16}){
            var p=new Point(area.X+dx,area.Y+dy);
            var bar=new Rectangle(p.X-(side==1?32:384)*gap/36,p.Y+shift*gap/36,416*gap/36,96*gap/36);
            var q=WpsPdf.Place(p,area,bar,gap);
            var badge=new Rectangle(q.X,q.Y,36,36);
            if(!area.Contains(badge)||badge.IntersectsWith(Rectangle.Inflate(bar,gap/3,gap/3))){Console.WriteLine("Collision: "+area+" "+p+" "+bar+" "+badge+" gap "+gap);Environment.Exit(1);}
            if(!area.Contains(new Rectangle(WpsPdf.Place(p,area,Rectangle.Empty,gap),new Size(36,36))))throw new Exception("Fallback outside screen");
            count++;
        }
        Console.WriteLine("Passed "+count+" placements plus no-toolbar fallbacks.");
    }
}
