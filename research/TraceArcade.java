import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.program.model.listing.*;
import ghidra.program.model.scalar.Scalar;
import java.io.*;
public class TraceArcade extends GhidraScript {
 public void run() throws Exception {
  var dc=new DecompInterface();dc.openProgram(currentProgram);
  try(var out=new PrintWriter(new File(System.getProperty("user.home"),"trace.txt"))){
   for(String arg:getScriptArgs()){
    if(arg.equals("ids")){
     var it=currentProgram.getListing().getInstructions(true);
     while(it.hasNext()){var i=it.next();for(Object o:i.getInputObjects())if(o instanceof Scalar s && (s.getUnsignedValue()==0x202c || s.getUnsignedValue()==0x2dc8))out.println("MATCH "+i+" "+i.getAddress()+" "+getFunctionContaining(i.getAddress()));}continue;
    }
    var a=toAddr(Long.parseLong(arg,16));var f=getFunctionAt(a);
    if(f==null){disassemble(a);f=createFunction(a,null);}
    if(f==null){out.println("Missing "+a+" "+getInstructionAt(a));continue;}
    if(f.isThunk())f=f.getThunkedFunction(true);
    out.println("FUNCTION "+arg+" "+f.getEntryPoint()+" "+f+" callers "+f.getCallingFunctions(monitor));
    var r=dc.decompileFunction(f,15,monitor);out.println(r.decompileCompleted()?r.getDecompiledFunction().getC():r.getErrorMessage());out.flush();
   }
  }finally{dc.dispose();}
 }
}
