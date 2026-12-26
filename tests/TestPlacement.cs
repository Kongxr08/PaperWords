using System;
using System.Drawing;
class TestPlacement{
    static void Main(){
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
