"""Small five-minute holding charts and durable net/realized/unrealized account plot."""
import tkinter as tk
from decimal import Decimal as D

PANEL='#121d2b';MUTED='#8d9db1';GREEN='#51d6a0';RED='#ff8796';BLUE='#7ba9ff';ORANGE='#edb766'

class MiniChart(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,width=70,height=26,bg=PANEL,highlightthickness=0)
        self.points=[];self.last_stamp=None;self.stale=False
        self.bind('<Configure>',lambda _:self.draw())
    def render(self,points):
        # Each source close is five-minute history, not a live tick.
        stamp=points[-1][0] if points else None
        import time
        stale=stamp is not None and time.time()-stamp>420
        if stamp==self.last_stamp and stale==self.stale:return
        self.stale=stale;self.last_stamp=stamp;self.points=points[-289:];self.draw()
    def draw(self):
        self.delete('all')
        if len(self.points)<2:
            self.create_text(35,13,text='5m …',fill=MUTED,font=('DejaVu Sans',7));return
        values=[float(p) for _,p in self.points];lo=min(values);hi=max(values)
        spread=max(hi-lo,abs(hi)*.00001);w=self.winfo_width();h=self.winfo_height()
        points=[];start=self.points[0][0];duration=max(1,self.points[-1][0]-start)
        for (stamp,_),value in zip(self.points,values):points.extend((2+(stamp-start)/duration*(w-4),h-3-(value-lo)/spread*(h-6)))
        self.create_line(*points,fill=MUTED if self.stale else GREEN if values[-1]>=values[0] else RED,width=1.5)
        if self.stale:self.create_text(3,3,text='old',fill=MUTED,anchor='nw',font=('DejaVu Sans',6))

class PerformanceChart(tk.Canvas):
    def __init__(self,parent):
        super().__init__(parent,bg=PANEL,height=145,highlightthickness=0)
        self.rows=[];self.initial=D(0)
        self.bind('<Configure>',lambda _:self.draw())
        self.bind('<Motion>',self.hover)
        self.bind('<Leave>',lambda _:self.delete('hover'))
    def render(self,rows,initial):self.rows=rows;self.initial=D(initial);self.draw()
    def draw(self):
        self.delete('all');w=self.winfo_width();h=self.winfo_height();left=48;right=w-12;top=18;bottom=h-24
        if not self.rows:
            self.create_text(w/2,h/2,text='No fresh valuation history yet',fill=MUTED,font=('DejaVu Sans',8));return
        series=[[(r['time'],float(D(r['equity'])-self.initial)) for r in self.rows],[(r['time'],float(r['realized'])) for r in self.rows],[(r['time'],float(r['unrealized'])) for r in self.rows]]
        values=[0]+[p for points in series for _,p in points];lo=min(values);hi=max(values);pad=max(.01,(hi-lo)*.1);lo-=pad;hi+=pad
        start=self.rows[0]['time'];end=max(start+1,self.rows[-1]['time'])
        y=lambda value:bottom-(value-lo)/(hi-lo)*(bottom-top)
        self.create_line(left,y(0),right,y(0),fill=MUTED,dash=(3,3))
        for value in (lo,hi):self.create_text(left-4,y(value),text=f'{value:+.2f}',fill=MUTED,anchor='e',font=('DejaVu Sans',7))
        for index,color in ((1,BLUE),(2,ORANGE),(0,GREEN if series[0][-1][1]>=0 else RED)):
            points=series[index]
            segments=[];coords=[]
            for (stamp,value),row in zip(points,self.rows):
                if row.get('gap_before') and coords:segments.append(coords);coords=[]
                coords.extend((left+(stamp-start)/(end-start)*(right-left),y(value)))
            if coords:segments.append(coords)
            for coords in segments:
                if len(coords)>2:self.create_line(*coords,fill=color,width=2 if points is series[0] else 1)
                else:self.create_oval(coords[0]-2,coords[1]-2,coords[0]+2,coords[1]+2,fill=color,outline='')
        self.create_text(left,bottom+13,text='Net · realized (blue) · unrealized (gold)',fill=MUTED,anchor='w',font=('DejaVu Sans',7))
    def hover(self,event):
        if not self.rows:return
        self.delete('hover');w=max(1,self.winfo_width()-60)
        start=self.rows[0]['time'];end=self.rows[-1]['time'];stamp=start+max(0,min(1,(event.x-48)/w))*(end-start)
        row=min(self.rows,key=lambda r:abs(r['time']-stamp))
        from .dashboard import timestamp
        text=f"{timestamp(row['time'])}  Net ${D(row['equity'])-self.initial:+.3f}"
        self.create_text(50,8,text=text,fill=MUTED,anchor='w',font=('DejaVu Sans',7),tags='hover')
